"""Prépare le cas OpenFOAM de la voiture (DrivAer, jeu de données DrivAerML, CC BY-SA 4.0).

Lancé dans le workflow GitHub `cfd3d.yml`, jamais en local (le calcul est trop lourd).

1. Télécharge la géométrie (STL de la course 1 de DrivAerML, en mètres, sol à z = −0,3176).
2. Fusionne les sommets, décime : ~500 k triangles pour snappyHexMesh, ~120 k pour le rendu.
3. Écrit le cas : demi-voiture (plan de symétrie y = 0), sol mobile, 100 km/h, simpleFoam
   k-ω SST, maillage snappyHexMesh (boîtes de raffinement autour de la voiture et du sillage),
   fonctions de sortie : coefficients d'effort, lignes de courant, pression sur la carrosserie.

Usage : python generator/cfd/prepare.py <dossier du cas> [--quick]
"""

from __future__ import annotations

import argparse
import json
import math
import urllib.request
from pathlib import Path

import numpy as np

STL_URL = "https://huggingface.co/datasets/neashton/drivaerml/resolve/main/run_1/drivaer_1.stl"
Z_GROUND = -0.3176          # sol du jeu de données (centre des efforts, geo_ref_1.csv)
A_REF = 2.223               # aire frontale de référence, voiture entière (m², geo_ref_1.csv)
L_REF = 2.972               # empattement (m)
CD_REF = 0.3035             # Cd de la course 1 dans DrivAerML (calcul instationnaire haute fidélité)
U_INF = 100 / 3.6           # 100 km/h
NU = 1.5e-5                 # air, m²/s


# --------------------------------------------------------------------------- STL


def read_stl(path: Path) -> np.ndarray:
    """Triangles (n, 3, 3) float32, STL binaire ou ASCII."""
    raw = path.read_bytes()
    n = int.from_bytes(raw[80:84], "little")
    if 84 + 50 * n == len(raw):
        rec = np.frombuffer(raw, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                            count=n, offset=84)
        return rec["v"].copy()
    vals = [line.split()[1:] for line in raw.decode("ascii", "ignore").splitlines() if line.strip().startswith("vertex")]
    return np.array(vals, np.float32).reshape(-1, 3, 3)


def weld(tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Soupe de triangles → (sommets uniques, faces)."""
    v, inv = np.unique(tris.reshape(-1, 3), axis=0, return_inverse=True)
    f = inv.reshape(-1, 3).astype(np.int64)
    keep = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])
    return v.astype(np.float64), f[keep]


def decimate(v: np.ndarray, f: np.ndarray, target: int) -> tuple[np.ndarray, np.ndarray]:
    import fast_simplification

    if len(f) <= target:
        return v, f
    v2, f2 = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32), 1 - target / len(f))
    return v2.astype(np.float64), f2.astype(np.int64)


def write_stl(path: Path, v: np.ndarray, f: np.ndarray, name: str = "car",
              note: str = "DrivAerML run 1, CC BY-SA 4.0") -> None:
    t = v[f].astype(np.float32)
    nrm = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-20)
    rec = np.zeros(len(f), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"], rec["v"] = nrm, t
    head = f"{name} ({note})".encode().ljust(80, b" ")
    path.write_bytes(head + np.uint32(len(f)).tobytes() + rec.tobytes())


# --------------------------------------------------------------------------- dictionnaires


def foam(cls: str, obj: str, body: str, location: str = "") -> str:
    loc = f'    location    "{location}";\n' if location else ""
    return ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n"
            f"    class       {cls};\n{loc}    object      {obj};\n}}\n\n{body.strip()}\n")


def vec(p) -> str:
    return "(" + " ".join(f"{x:.4f}" for x in p) + ")"


def fields(U: float) -> dict[str, str]:
    I, L = 0.005, 0.1                                     # intensité, échelle de turbulence amont
    k = 1.5 * (U * I) ** 2
    om = math.sqrt(k) / (0.09 ** 0.25 * L)
    const = '    #includeEtc "caseDicts/setConstraintTypes"\n'
    slip = "    top { type slip; }\n    side { type slip; }\n"
    return {
        "U": foam("volVectorField", "U", f"""
dimensions [0 1 -1 0 0 0 0];
internalField uniform ({U:.4f} 0 0);
boundaryField
{{
{const}    inlet {{ type fixedValue; value $internalField; }}
    outlet {{ type inletOutlet; inletValue uniform (0 0 0); value $internalField; }}
    ground {{ type fixedValue; value $internalField; }}   // sol mobile, à la vitesse de l'air
{slip}    car {{ type noSlip; }}
}}"""),
        "p": foam("volScalarField", "p", f"""
dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;
boundaryField
{{
{const}    inlet {{ type zeroGradient; }}
    outlet {{ type fixedValue; value uniform 0; }}
    ground {{ type zeroGradient; }}
{slip.replace('slip', 'zeroGradient')}    car {{ type zeroGradient; }}
}}"""),
        "k": foam("volScalarField", "k", f"""
dimensions [0 2 -2 0 0 0 0];
internalField uniform {k:.6g};
boundaryField
{{
{const}    inlet {{ type fixedValue; value $internalField; }}
    outlet {{ type inletOutlet; inletValue $internalField; value $internalField; }}
    ground {{ type kqRWallFunction; value $internalField; }}
{slip.replace('slip', 'zeroGradient')}    car {{ type kqRWallFunction; value $internalField; }}
}}"""),
        "omega": foam("volScalarField", "omega", f"""
dimensions [0 0 -1 0 0 0 0];
internalField uniform {om:.6g};
boundaryField
{{
{const}    inlet {{ type fixedValue; value $internalField; }}
    outlet {{ type inletOutlet; inletValue $internalField; value $internalField; }}
    ground {{ type omegaWallFunction; value $internalField; }}
{slip.replace('slip', 'zeroGradient')}    car {{ type omegaWallFunction; value $internalField; }}
}}"""),
        "nut": foam("volScalarField", "nut", f"""
dimensions [0 2 -1 0 0 0 0];
internalField uniform 0;
boundaryField
{{
{const}    inlet {{ type calculated; value uniform 0; }}
    outlet {{ type calculated; value uniform 0; }}
    ground {{ type nutkWallFunction; value uniform 0; }}
{slip.replace('slip', 'calculated; value uniform 0')}    car {{ type nutkWallFunction; value uniform 0; }}
}}"""),
    }


def write_case(case: Path, bb: np.ndarray, quick: bool, end_iter: int) -> dict:
    (xmin, ymin, zmin), (xmax, ymax, zmax) = bb
    zg = Z_GROUND
    L = xmax - xmin
    h = 0.32                                             # maille de base (m)
    dom_min = np.array([xmin - 2 * L, 0.0, zg])
    dom_max = np.array([xmax + 4 * L, 5.0, zg + 5.0])
    n = np.maximum(np.round((dom_max - dom_min) / h).astype(int), 1)
    dom_max = dom_min + n * h

    lv = (3, 4) if quick else (4, 5)
    boxes = [
        ("box1", 2, (xmin - 1.0, 0, zg), (xmax + 4.0, ymax + 0.6, zmax + 0.6)),
        ("box2", 3, (xmin - 0.4, 0, zg), (xmax + 3.0, ymax + 0.3, zmax + 0.3)),
    ]
    if not quick:
        boxes.append(("box3", 4, (xmin - 0.15, 0, zg), (xmax + 0.6, ymax + 0.1, zmax + 0.12)))

    # graines des lignes de courant : grille dans un plan amont, demi-largeur (miroir au rendu)
    xs = xmin - 0.6
    ys = np.linspace(0.03, ymax + 0.35, 9 if quick else 18)
    zs = np.linspace(zg + 0.05, zmax + 0.35, 10 if quick else 22)
    seeds = " ".join(vec((xs, y, z)) for z in zs for y in ys)

    s, c = case / "system", case / "constant"
    for d in (s, c / "triSurface", case / "0.orig"):
        d.mkdir(parents=True, exist_ok=True)

    (s / "blockMeshDict").write_text(foam("dictionary", "blockMeshDict", f"""
scale 1;
vertices
(
    ({dom_min[0]:.4f} {dom_min[1]:.4f} {dom_min[2]:.4f}) ({dom_max[0]:.4f} {dom_min[1]:.4f} {dom_min[2]:.4f})
    ({dom_max[0]:.4f} {dom_max[1]:.4f} {dom_min[2]:.4f}) ({dom_min[0]:.4f} {dom_max[1]:.4f} {dom_min[2]:.4f})
    ({dom_min[0]:.4f} {dom_min[1]:.4f} {dom_max[2]:.4f}) ({dom_max[0]:.4f} {dom_min[1]:.4f} {dom_max[2]:.4f})
    ({dom_max[0]:.4f} {dom_max[1]:.4f} {dom_max[2]:.4f}) ({dom_min[0]:.4f} {dom_max[1]:.4f} {dom_max[2]:.4f})
);
blocks ( hex (0 1 2 3 4 5 6 7) ({n[0]} {n[1]} {n[2]}) simpleGrading (1 1 1) );
boundary
(
    inlet  {{ type patch; faces ((0 4 7 3)); }}
    outlet {{ type patch; faces ((1 2 6 5)); }}
    ground {{ type wall; faces ((0 3 2 1)); }}
    top    {{ type patch; faces ((4 5 6 7)); }}
    sym    {{ type symmetryPlane; faces ((0 1 5 4)); }}
    side   {{ type patch; faces ((3 7 6 2)); }}
);
"""))
    (s / "surfaceFeatureExtractDict").write_text(foam("dictionary", "surfaceFeatureExtractDict", """
car.stl
{
    extractionMethod    extractFromSurface;
    includedAngle       150;
    subsetFeatures { nonManifoldEdges no; openEdges yes; }
    writeObj            no;
}"""))
    regions = "\n".join(f"        {name} {{ mode inside; levels ((1e15 {lev})); }}" for name, lev, _, _ in boxes)
    geo = "\n".join(f"    {name} {{ type searchableBox; min {vec(a)}; max {vec(b)}; }}" for name, _, a, b in boxes)
    (s / "snappyHexMeshDict").write_text(foam("dictionary", "snappyHexMeshDict", f"""
castellatedMesh true;
snap            true;
addLayers       false;

geometry
{{
    car.stl {{ type triSurfaceMesh; name car; }}
{geo}
}}

castellatedMeshControls
{{
    maxLocalCells       2000000;
    maxGlobalCells      6000000;
    minRefinementCells  10;
    maxLoadUnbalance    0.10;
    nCellsBetweenLevels 3;
    features ( {{ file "car.eMesh"; level {lv[0]}; }} );
    refinementSurfaces {{ car {{ level ({lv[0]} {lv[1]}); patchInfo {{ type wall; }} }} }}
    resolveFeatureAngle 30;
    refinementRegions
    {{
{regions}
    }}
    locationInMesh ({xmin - 1.5:.4f} 2.0 1.0);
    allowFreeStandingZoneFaces true;
}}

snapControls
{{
    nSmoothPatch 3;
    tolerance 2.0;
    nSolveIter 50;
    nRelaxIter 5;
    nFeatureSnapIter 10;
    implicitFeatureSnap false;
    explicitFeatureSnap true;
    multiRegionFeatureSnap false;
}}

addLayersControls
{{
    relativeSizes true;
    layers {{ }}
    expansionRatio 1.0;
    finalLayerThickness 0.3;
    minThickness 0.1;
    nGrow 0;
    featureAngle 60;
    slipFeatureAngle 30;
    nRelaxIter 3;
    nSmoothSurfaceNormals 1;
    nSmoothNormals 3;
    nSmoothThickness 10;
    maxFaceThicknessRatio 0.5;
    maxThicknessToMedialRatio 0.3;
    minMedialAxisAngle 90;
    nBufferCellsNoExtrude 0;
    nLayerIter 50;
}}

meshQualityControls
{{
    #includeEtc "caseDicts/meshQualityDict"
    nSmoothScale 4;
    errorReduction 0.75;
}}

mergeTolerance 1e-6;
"""))
    (s / "decomposeParDict").write_text(foam("dictionary", "decomposeParDict", """
numberOfSubdomains 4;
method scotch;"""))
    (s / "fvSchemes").write_text(foam("dictionary", "fvSchemes", """
ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; grad(U) cellLimited Gauss linear 1; }
divSchemes
{
    default none;
    div(phi,U) bounded Gauss linearUpwindV grad(U);
    div(phi,k) bounded Gauss upwind;
    div(phi,omega) bounded Gauss upwind;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited corrected 0.33; }
interpolationSchemes { default linear; }
snGradSchemes { default limited corrected 0.33; }
wallDist { method meshWave; }"""))
    (s / "fvSolution").write_text(foam("dictionary", "fvSolution", """
solvers
{
    p { solver GAMG; tolerance 1e-7; relTol 0.1; smoother GaussSeidel; }
    Phi { $p; }
    "(U|k|omega)" { solver smoothSolver; smoother GaussSeidel; tolerance 1e-8; relTol 0.1; nSweeps 1; }
}
SIMPLE { nNonOrthogonalCorrectors 0; consistent yes; }
potentialFlow { nNonOrthogonalCorrectors 10; }
relaxationFactors { equations { U 0.9; k 0.7; omega 0.7; } }"""))
    (s / "controlDict").write_text(foam("dictionary", "controlDict", f"""
application     simpleFoam;
startFrom       latestTime;
startTime       0;
stopAt          endTime;
endTime         {end_iter};
deltaT          1;
writeControl    timeStep;
writeInterval   {end_iter};
purgeWrite      1;
writeFormat     binary;
writePrecision  7;
writeCompression off;
timeFormat      general;
timePrecision   6;
runTimeModifiable true;

functions
{{
    forceCoeffs1
    {{
        type            forceCoeffs;
        libs            (forces);
        writeControl    timeStep;
        writeInterval   1;
        log             yes;
        patches         (car);
        rho             rhoInf;
        rhoInf          1;
        CofR            (1.493 0 {Z_GROUND});
        liftDir         (0 0 1);
        dragDir         (1 0 0);
        pitchAxis       (0 1 0);
        magUInf         {U_INF:.4f};
        lRef            {L_REF};
        Aref            {A_REF / 2};          // demi-voiture
    }}
    streamLines
    {{
        type            streamLine;
        libs            (fieldFunctionObjects);
        writeControl    writeTime;
        setFormat       vtk;
        formatOptions   {{ vtk {{ format ascii; }} }}
        U               U;
        direction       forward;
        fields          (U);
        lifeTime        20000;
        nSubCycle       5;
        cloud           particleTracks;
        seedSampleSet
        {{
            type    cloud;
            axis    xyz;
            points  ({seeds});
        }}
    }}
    surfaces
    {{
        type            surfaces;
        libs            (sampling);
        writeControl    writeTime;
        surfaceFormat   raw;
        fields          (p);
        interpolationScheme cellPoint;
        surfaces
        {{
            car {{ type patch; patches (car); interpolate false; }}
        }}
    }}
}}"""))
    (c / "transportProperties").write_text(foam("dictionary", "transportProperties", f"""
transportModel Newtonian;
nu {NU};"""))
    (c / "turbulenceProperties").write_text(foam("dictionary", "turbulenceProperties", """
simulationType RAS;
RAS { RASModel kOmegaSST; turbulence on; printCoeffs on; }"""))
    for name, txt in fields(U_INF).items():
        (case / "0.orig" / name).write_text(txt)
    return {"domain_min": dom_min.tolist(), "domain_max": dom_max.tolist(), "base_cells": n.tolist(),
            "base_size_m": h, "surface_levels": list(lv), "boxes": [[b[0], b[1]] for b in boxes],
            "seeds": int(len(ys) * len(zs)), "end_iter": end_iter}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", type=Path)
    ap.add_argument("--quick", action="store_true", help="maillage grossier, peu d'itérations (essai du pipeline)")
    ap.add_argument("--stl", type=Path, help="STL déjà téléchargé")
    ap.add_argument("--render-mesh", type=Path, default=Path("cfd-out/render_mesh.npz"))
    args = ap.parse_args()

    args.case.mkdir(parents=True, exist_ok=True)
    stl = args.stl or args.case.parent / "drivaer_1.stl"
    if not stl.exists():
        print("téléchargement de la géométrie DrivAerML (run 1)", flush=True)
        urllib.request.urlretrieve(STL_URL, stl)
    tris = read_stl(stl)
    v, f = weld(tris)
    bb = np.array([v.min(0), v.max(0)])
    print(f"STL : {len(tris)} triangles, {len(v)} sommets ; boîte {bb[0].round(3)} → {bb[1].round(3)}", flush=True)
    vs, fs = decimate(v, f, 150_000 if args.quick else 500_000)
    (args.case / "constant" / "triSurface").mkdir(parents=True, exist_ok=True)
    write_stl(args.case / "constant" / "triSurface" / "car.stl", vs, fs)
    vr, fr = decimate(v, f, 120_000)
    args.render_mesh.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.render_mesh, v=vr.astype(np.float32), f=fr.astype(np.int32))
    print(f"décimation : {len(fs)} triangles pour le maillage, {len(fr)} pour le rendu", flush=True)
    info = write_case(args.case, bb, args.quick, 60 if args.quick else 1500)
    info |= {"stl_triangles": int(len(tris)), "bbox": bb.tolist(), "u_inf": U_INF, "nu": NU,
             "a_ref": A_REF, "l_ref": L_REF, "cd_ref_drivaerml": CD_REF, "quick": args.quick,
             "reynolds_l": U_INF * float(bb[1, 0] - bb[0, 0]) / NU}
    (args.render_mesh.parent / "case.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info), flush=True)


if __name__ == "__main__":
    main()
