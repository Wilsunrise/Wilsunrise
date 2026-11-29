"""Prépare le cas OpenFOAM de l'avion (NASA Common Research Model, aile, fuselage et empennage horizontal).

Lancé dans le workflow `profile.yml` (tâche « avion »), pas en local : le calcul est trop lourd.

1. Télécharge la géométrie : IGES du CRM aile-fuselage-empennage (empennage horizontal calé à 0°),
   4ᵉ Drag Prediction Workshop (DPW4_wbt_ih+0_v03), demi-avion y ≥ 0, en pouces, publié par la NASA.
   Le CRM n'a ni dérive ni moteurs dans cette configuration : rien n'est ajouté.
2. Maille ses surfaces avec gmsh (OpenCASCADE, faces cousues à 1 mm), passe en mètres, cabre
   l'avion de ALPHA autour du point de référence des moments : l'air arrive selon +x, la portance
   est selon +z et la traînée selon +x, sans tourner le domaine.
3. Écrit le cas : demi-modèle (plan de symétrie y = 0), vol libre à vitesse de décollage, simpleFoam
   k-ω SST avec lois de paroi, snappyHexMesh raffiné sur l'aile, en bout d'aile et dans le sillage
   du tourbillon, lignes de courant semées pour le tourbillon de bout d'aile, l'extrados et le
   fuselage, suivies dans les deux sens : elles partent de l'entrée du domaine et filent loin derrière.

Usage : python generator/cfd/plane.py <dossier du cas> [--quick] [--iges fichier] [--meta dossier]
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import shutil
import sys
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare import decimate, foam, vec, write_stl  # noqa: E402

IGES_URL = "https://www.nasa.gov/wp-content/uploads/2013/03/DPW4_wbt_ihp0_v03.igs_.gz"
INCH = 0.0254
# Références du CRM (DPW4), avion complet : S_ref = 594 720 in², c_ref = 275,8 in,
# point de référence des moments (1325,9 ; 0 ; 177,95) in.
S_REF = 594_720 * INCH ** 2           # 383,7 m²
C_REF = 275.8 * INCH                  # 7,005 m
MRC = np.array([1325.9, 0.0, 177.95]) * INCH
ALPHA = 8.0                           # incidence (degrés)
U_INF = 80.0                          # m/s, vitesse de décollage (288 km/h)
NU = 1.5e-5                           # air, m²/s
GEOMETRY = "NASA Common Research Model, aile-fuselage-empennage (DPW4_wbt_ih+0_v03), NASA"


# --------------------------------------------------------------------------- géométrie


def mesh_iges(path: Path, size_mm: float = 250, sew_mm: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Surfaces IGES → triangles (sommets en mètres, faces). Faces cousues : bords communs conformes."""
    import gmsh

    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.occ.importShapes(str(path))
    gmsh.model.occ.healShapes([], sew_mm, True, True, True, True, False)
    gmsh.model.occ.synchronize()
    gmsh.option.setNumber("Mesh.MeshSizeMax", size_mm)          # OpenCASCADE travaille en mm
    gmsh.option.setNumber("Mesh.MeshSizeMin", size_mm / 20)
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 24)
    gmsh.option.setNumber("Mesh.Algorithm", 6)
    gmsh.model.mesh.generate(2)
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    order = np.argsort(tags)
    tags, xyz = tags[order], xyz.reshape(-1, 3)[order] / 1000.0
    tris = []
    for dim, tag in gmsh.model.getEntities(2):
        types, _, nodes = gmsh.model.mesh.getElements(dim, tag)
        for t, n in zip(types, nodes):
            if t == 2:
                tris.append(n.reshape(-1, 3))
    gmsh.finalize()
    f = np.searchsorted(tags, np.concatenate(tris)).astype(np.int64)
    return xyz.astype(np.float64), f


def pitch(v: np.ndarray, deg: float, about: np.ndarray) -> np.ndarray:
    """Cabre l'avion (rotation autour de y) : le nez (x petit) monte."""
    a = math.radians(deg)
    r = v - about
    x = r[:, 0] * math.cos(a) + r[:, 2] * math.sin(a)
    z = -r[:, 0] * math.sin(a) + r[:, 2] * math.cos(a)
    return np.c_[x, r[:, 1], z] + about


def mirror(v: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Demi-avion + son miroir (y → −y, faces retournées) : avion complet."""
    return np.r_[v, v * [1, -1, 1]], np.r_[f, f[:, ::-1] + len(v)]


def landmarks(v: np.ndarray) -> dict:
    """Bout d'aile (bord d'attaque, bord de fuite) et bord d'attaque le long de l'envergure."""
    ymax = float(v[:, 1].max())
    tip = v[v[:, 1] > ymax - 0.3]
    le, te = tip[tip[:, 0].argmin()], tip[tip[:, 0].argmax()]
    stations = []
    for y in np.linspace(4.0, ymax - 1.0, 26):
        s = v[np.abs(v[:, 1] - y) < 0.15]
        if len(s):
            p = s[s[:, 0].argmin()]
            stations.append([float(p[0]), float(y), float(p[2])])
    x0 = float(v[:, 0].min()) + 10.0                    # fuselage avant, 10 m derrière le nez
    s = v[np.abs(v[:, 0] - x0) < 0.2]
    fus = [x0, float(s[:, 1].max()), float(s[:, 2].min()), float(s[:, 2].max())]   # x, demi-largeur, z bas, z haut
    tail = v[(v[:, 0] > 54.0) & (v[:, 1] > 3.2)]           # empennage horizontal, hors du fuselage
    return {"semispan": ymax, "tip_le": le.tolist(), "tip_te": te.tolist(), "le_stations": stations,
            "fuselage": fus, "tail": [tail.min(0).tolist(), tail.max(0).tolist()]}


# --------------------------------------------------------------------------- cas


def fields(U: float) -> dict[str, str]:
    I, L = 0.005, 1.0                                     # intensité, échelle de turbulence amont
    k = 1.5 * (U * I) ** 2
    om = math.sqrt(k) / (0.09 ** 0.25 * L)
    const = '    #includeEtc "caseDicts/setConstraintTypes"\n'
    far = "    \"(top|bottom|side)\" {{ type {}; }}\n"
    return {
        "U": foam("volVectorField", "U", f"""
dimensions [0 1 -1 0 0 0 0];
internalField uniform ({U:.4f} 0 0);
boundaryField
{{
{const}    inlet {{ type fixedValue; value $internalField; }}
    outlet {{ type inletOutlet; inletValue uniform (0 0 0); value $internalField; }}
{far.format('slip')}    plane {{ type noSlip; }}
}}"""),
        "p": foam("volScalarField", "p", f"""
dimensions [0 2 -2 0 0 0 0];
internalField uniform 0;
boundaryField
{{
{const}    inlet {{ type zeroGradient; }}
    outlet {{ type fixedValue; value uniform 0; }}
{far.format('zeroGradient')}    plane {{ type zeroGradient; }}
}}"""),
        "k": foam("volScalarField", "k", f"""
dimensions [0 2 -2 0 0 0 0];
internalField uniform {k:.6g};
boundaryField
{{
{const}    inlet {{ type fixedValue; value $internalField; }}
    outlet {{ type inletOutlet; inletValue $internalField; value $internalField; }}
{far.format('zeroGradient')}    plane {{ type kqRWallFunction; value $internalField; }}
}}"""),
        "omega": foam("volScalarField", "omega", f"""
dimensions [0 0 -1 0 0 0 0];
internalField uniform {om:.6g};
boundaryField
{{
{const}    inlet {{ type fixedValue; value $internalField; }}
    outlet {{ type inletOutlet; inletValue $internalField; value $internalField; }}
{far.format('zeroGradient')}    plane {{ type omegaWallFunction; value $internalField; }}
}}"""),
        "nut": foam("volScalarField", "nut", f"""
dimensions [0 2 -1 0 0 0 0];
internalField uniform 0;
boundaryField
{{
{const}    inlet {{ type calculated; value uniform 0; }}
    outlet {{ type calculated; value uniform 0; }}
{far.format('calculated; value uniform 0')}    plane {{ type nutkWallFunction; value uniform 0; }}
}}"""),
    }


def seeds(lm: dict) -> dict[str, list]:
    """Graines des lignes de courant (demi-envergure, y ≥ 0 ; le miroir est fait à l'export).

    Toutes sont suivies dans les deux sens : chaque ligne part de l'entrée du domaine, passe par sa
    graine et file jusqu'à la sortie.
    - Surf : extrados (une graine juste au-dessus du bord d'attaque, à chaque station d'envergure) et
      fuselage (cinq graines autour du fuselage avant, de dessus à dessous) ;
    - Tip : grille juste devant le bout d'aile, surtout sous l'aile (l'air de l'intrados contourne le
      bout et s'enroule) ;
    - Core : anneaux autour du cœur estimé du tourbillon, 2 m derrière le bout d'aile.
    """
    b, le, te = lm["semispan"], np.array(lm["tip_le"]), np.array(lm["tip_te"])
    surf = [(x - 1.0, y, z + 0.25) for x, y, z in lm["le_stations"][::2]]
    x0, ry, zlo, zhi = lm["fuselage"]
    zc, rz = 0.5 * (zlo + zhi), 0.5 * (zhi - zlo)
    surf += [(x0, (ry + 0.3) * math.sin(a), zc + (rz + 0.3) * math.cos(a)) for a in np.radians([15, 55, 90, 125, 165])]
    tip = [(le[0] - 1.0, y, z) for z in np.linspace(le[2] - 1.0, le[2] + 0.1, 6)
           for y in np.linspace(b - 2.0, b + 0.4, 8)]
    c = te + [2.0, -0.4, 0.3]
    core = [(c[0], c[1] + r * math.cos(t), c[2] + r * math.sin(t))
            for r in (0.15, 0.3, 0.5, 0.8, 1.2) for t in np.linspace(0, 2 * math.pi, 10, endpoint=False)]
    return {"streamLinesSurf": surf, "streamLinesTip": tip, "streamLinesCore": core}


def streamline_fn(name: str, pts: list, direction: str) -> str:
    return f"""
    {name}
    {{
        type            streamLine;
        libs            (fieldFunctionObjects);
        writeControl    writeTime;
        setFormat       vtk;
        formatOptions   {{ vtk {{ format ascii; }} }}
        U               U;
        direction       {direction};
        fields          (U);
        lifeTime        40000;
        nSubCycle       5;
        cloud           {name}Tracks;
        seedSampleSet
        {{
            type    cloud;
            axis    xyz;
            points  ({" ".join(vec(p) for p in pts)});
        }}
    }}"""


def write_case(case: Path, bb: np.ndarray, lm: dict, end_iter: int) -> dict:
    (xmin, ymin, zmin), (xmax, ymax, zmax) = bb
    L = xmax - xmin
    h = 5.12                                             # maille de base (m) : niveau n → h / 2ⁿ
    zc = 0.5 * (zmin + zmax)
    dom_min = np.array([xmin - 1.0 * L, 0.0, zc - 1.3 * L])
    dom_max = np.array([xmax + 2.2 * L, 1.5 * L, zc + 1.3 * L])
    n = np.maximum(np.round((dom_max - dom_min) / h).astype(int), 1)
    dom_max = dom_min + n * h

    b, le, te = lm["semispan"], np.array(lm["tip_le"]), np.array(lm["tip_te"])
    boxes = [   # (nom, niveau, min, max)
        ("far", 2, (xmin - 15, 0, zmin - 15), (xmax + 75, b + 18, zmax + 15)),
        ("near", 3, (xmin - 3, 0, zmin - 4), (xmax + 45, b + 4, zmax + 6)),
        ("wing", 4, (le[0] - 22, 0, min(zmin, te[2]) - 1.5), (te[0] + 3, b + 1.5, zmax + 1.5)),
        ("wake", 4, (le[0] - 1, b - 6, te[2] - 4.5), (xmax + 45, b + 2.5, te[2] + 4.0)),
        ("tail", 4, tuple(np.array(lm["tail"][0]) - [1.5, 3.5, 1.5]), tuple(np.array(lm["tail"][1]) + [6.0, 1.5, 1.5])),
        ("vortex", 5, (le[0] - 1, b - 3.5, te[2] - 1.8), (te[0] + 40, b + 1.4, te[2] + 2.5)),
        ("tip", 6, (le[0] - 0.6, b - 1.5, te[2] - 0.8), (te[0] + 3, b + 0.6, le[2] + 0.8)),
    ]
    surf = (5, 6)                                        # 16 cm, 8 cm (courbure : bord d'attaque, bout d'aile)
    edges = 7                                            # 4 cm sur les arêtes vives (bord de fuite, bout d'aile)

    families = seeds(lm)
    s, c = case / "system", case / "constant"
    for d in (s, c / "triSurface", case / "0.orig"):
        d.mkdir(parents=True, exist_ok=True)
    corners = [(dom_min[0], dom_min[1], dom_min[2]), (dom_max[0], dom_min[1], dom_min[2]),
               (dom_max[0], dom_max[1], dom_min[2]), (dom_min[0], dom_max[1], dom_min[2]),
               (dom_min[0], dom_min[1], dom_max[2]), (dom_max[0], dom_min[1], dom_max[2]),
               (dom_max[0], dom_max[1], dom_max[2]), (dom_min[0], dom_max[1], dom_max[2])]
    (s / "blockMeshDict").write_text(foam("dictionary", "blockMeshDict", f"""
scale 1;
vertices
(
    {" ".join(vec(p) for p in corners)}
);
blocks ( hex (0 1 2 3 4 5 6 7) ({n[0]} {n[1]} {n[2]}) simpleGrading (1 1 1) );
boundary
(
    inlet  {{ type patch; faces ((0 4 7 3)); }}
    outlet {{ type patch; faces ((1 2 6 5)); }}
    bottom {{ type patch; faces ((0 3 2 1)); }}
    top    {{ type patch; faces ((4 5 6 7)); }}
    sym    {{ type symmetryPlane; faces ((0 1 5 4)); }}
    side   {{ type patch; faces ((3 7 6 2)); }}
);
"""))
    (s / "surfaceFeatureExtractDict").write_text(foam("dictionary", "surfaceFeatureExtractDict", """
plane.stl
{
    extractionMethod    extractFromSurface;
    includedAngle       150;
    subsetFeatures { nonManifoldEdges no; openEdges yes; }
    writeObj            no;
}"""))
    regions = "\n".join(f"        {nm} {{ mode inside; levels ((1e15 {lev})); }}" for nm, lev, _, _ in boxes)
    geo = "\n".join(f"    {nm} {{ type searchableBox; min {vec(a)}; max {vec(b_)}; }}" for nm, _, a, b_ in boxes)
    (s / "snappyHexMeshDict").write_text(foam("dictionary", "snappyHexMeshDict", f"""
castellatedMesh true;
snap            true;
addLayers       false;

geometry
{{
    plane.stl {{ type triSurfaceMesh; name plane; }}
{geo}
}}

castellatedMeshControls
{{
    maxLocalCells       2000000;
    maxGlobalCells      6000000;
    minRefinementCells  10;
    maxLoadUnbalance    0.10;
    nCellsBetweenLevels 3;
    features ( {{ file "plane.eMesh"; level {edges}; }} );
    refinementSurfaces {{ plane {{ level ({surf[0]} {surf[1]}); patchInfo {{ type wall; }} }} }}
    resolveFeatureAngle 30;
    refinementRegions
    {{
{regions}
    }}
    locationInMesh ({xmin - 0.5 * L:.4f} {0.5 * L:.4f} {zc:.4f});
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
        patches         (plane);
        rho             rhoInf;
        rhoInf          1;
        CofR            {vec(MRC)};
        liftDir         (0 0 1);
        dragDir         (1 0 0);
        pitchAxis       (0 1 0);
        magUInf         {U_INF:.4f};
        lRef            {C_REF:.5f};
        Aref            {S_REF / 2:.4f};          // demi-avion
    }}
{"".join(streamline_fn(name, pts, "bidirectional") for name, pts in families.items())}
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
            plane {{ type patch; patches (plane); interpolate false; }}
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
            "base_size_m": h, "surface_levels": list(surf), "edge_level": edges,
            "boxes": [[bx[0], bx[1]] for bx in boxes], "seeds": {k: len(v) for k, v in families.items()},
            "end_iter": end_iter}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", type=Path)
    ap.add_argument("--quick", action="store_true", help="même maillage, peu d'itérations (essai du pipeline)")
    ap.add_argument("--iges", type=Path, help="IGES déjà téléchargé (décompressé)")
    ap.add_argument("--meta", type=Path, default=Path("plane-out"), help="dossier : maillage de rendu, case.json")
    args = ap.parse_args()

    args.case.mkdir(parents=True, exist_ok=True)
    iges = args.iges or args.case.parent / "crm_wb.igs"
    if not iges.exists():
        print("téléchargement de la géométrie CRM (DPW4, aile-fuselage)", flush=True)
        gz = iges.with_suffix(".igs.gz")
        urllib.request.urlretrieve(IGES_URL, gz)
        with gzip.open(gz) as src, open(iges, "wb") as dst:
            shutil.copyfileobj(src, dst)
    v, f = mesh_iges(iges)
    v = pitch(v, ALPHA, MRC)
    bb_half = np.array([v.min(0), v.max(0)])
    lm = landmarks(v)
    print(f"surface : {len(f)} triangles ; boîte {bb_half[0].round(2)} → {bb_half[1].round(2)} ; "
          f"demi-envergure {lm['semispan']:.2f} m", flush=True)

    vs, fs = decimate(v, f, 250_000)                     # snappyHexMesh : avion complet (le corps traverse y = 0)
    (args.case / "constant" / "triSurface").mkdir(parents=True, exist_ok=True)
    write_stl(args.case / "constant" / "triSurface" / "plane.stl", *mirror(vs, fs), name="plane", note="NASA CRM, DPW4 wing-body")
    vr, fr_ = decimate(v, f, 60_000)                     # rendu : avion complet, 120 k triangles
    vr, fr_ = mirror(vr, fr_)
    args.meta.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.meta / "render_mesh.npz", v=vr.astype(np.float32), f=fr_.astype(np.int32))
    print(f"décimation : {2 * len(fs)} triangles pour le maillage, {len(fr_)} pour le rendu", flush=True)
    info = write_case(args.case, bb_half, lm, 120 if args.quick else 2000)
    info |= {"surface_triangles": int(len(f)), "bbox": bb_half.tolist(), "u_inf": U_INF, "nu": NU,
             "alpha_deg": ALPHA, "s_ref": S_REF, "c_ref": C_REF, "mrc": MRC.tolist(), "quick": args.quick,
             "reynolds_c": U_INF * C_REF / NU, "landmarks": lm, "geometry": GEOMETRY,
             "x_end": float(bb_half[1, 0] + 45.0)}
    (args.meta / "case.json").write_text(json.dumps(info, indent=1))
    print(json.dumps({k: v_ for k, v_ in info.items() if k != "landmarks"}), flush=True)


if __name__ == "__main__":
    main()
