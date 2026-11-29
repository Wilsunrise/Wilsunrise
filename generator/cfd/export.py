"""Exporte un calcul OpenFOAM (voiture ou avion) en fichiers compacts, pour le rendu three.js.

Entrées : le cas calculé (postProcessing/) et le maillage de rendu décimé (prepare.py, plane.py).
Sorties (dossier de sortie, publié sur la branche live-assets, sous cfd/) ; noms par défaut, ceux
de la voiture (avion : --prefix plane --body body --patch plane) :
- cfd-lines.bin : lignes de courant, rééchantillonnées à pas constant (--step), orientées dans le
  sens de l'écoulement, miroir y → −y compris ; par point : x, y, z (float32) puis |U|/U∞ (float16) ;
- cfd-car.bin : surface décimée : sommets (float32 × 3), faces (uint32 × 3), Cp aux
  sommets (float16) ;
- cfd.json : tailles et décalages des tableaux, Cx et Cz (moyenne des 200 dernières itérations),
  maillage, temps de calcul, références.

Usage : python generator/cfd/export.py <cas> <dossier de sortie> [--meta cfd-out] [--prefix …]
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np

STEP = 0.03          # pas de rééchantillonnage des lignes (m), voiture
X_END = 4.0          # on coupe les lignes à 4 m derrière la voiture (sauf x_end dans case.json)


def read_coeffs(case: Path) -> dict:
    files = sorted(case.glob("postProcessing/forceCoeffs1/*/coefficient*.dat"))
    if not files:
        raise SystemExit("coefficient.dat introuvable")
    rows, cols = [], None
    for fpath in files:
        for line in fpath.read_text().splitlines():
            if line.startswith("#"):
                h = line.lstrip("#").split()
                if h and h[0] == "Time":
                    cols = h
            elif line.strip():
                rows.append([float(x) for x in line.split()])
    a = np.array(rows)
    cd = a[:, cols.index("Cd")]
    cl = a[:, cols.index("Cl")] if "Cl" in cols else np.zeros_like(cd)
    tail = min(200, max(len(cd) // 4, 1))
    return {"cd": float(cd[-tail:].mean()), "cd_std_last": float(cd[-tail:].std()), "cl": float(cl[-tail:].mean()),
            "cd_history": cd[:: max(len(cd) // 100, 1)].round(4).tolist(), "iterations": int(a[-1, 0])}


def read_vtk_lines(path: Path) -> tuple[np.ndarray, list[np.ndarray], np.ndarray]:
    """VTK ancien format ASCII : POINTS, LINES et le champ U (VECTORS ou FIELD)."""
    tok = path.read_text().split()
    i = tok.index("POINTS")
    n = int(tok[i + 1])
    pts = np.array(tok[i + 3:i + 3 + 3 * n], float).reshape(n, 3)
    j = tok.index("LINES")
    nl, size = int(tok[j + 1]), int(tok[j + 2])
    conn = np.array(tok[j + 3:j + 3 + size], int)
    lines, k = [], 0
    if "OFFSETS" in tok[j + 3:j + 6]:                      # VTK ≥ 5 : OFFSETS puis CONNECTIVITY
        o = tok.index("OFFSETS", j)
        offs = np.array(tok[o + 2:o + 2 + nl], int)
        c = tok.index("CONNECTIVITY", o)
        cc = np.array(tok[c + 2:c + 2 + offs[-1]], int)
        lines = [cc[offs[q]:offs[q + 1]] for q in range(nl - 1)]
    else:
        for _ in range(nl):
            m = conn[k]
            lines.append(conn[k + 1:k + 1 + m])
            k += m + 1
    U = None
    for q, t in enumerate(tok):
        if t == "U" and q > j:
            if tok[q - 1] == "VECTORS":
                U = np.array(tok[q + 2:q + 2 + 3 * n], float).reshape(n, 3)
                break
            if tok[q + 1] == "3" and tok[q + 2] == str(n):
                U = np.array(tok[q + 4:q + 4 + 3 * n], float).reshape(n, 3)
                break
    if U is None:
        raise SystemExit(f"champ U introuvable dans {path}")
    return pts, lines, U


def _vtp_array(el, n_comp_default=1) -> np.ndarray:
    """DataArray VTK XML, en ASCII ou en binaire base64 inline (en-tête de taille UInt32/UInt64)."""
    import base64

    kind = {"Float32": "<f4", "Float64": "<f8", "Int32": "<i4", "Int64": "<i8", "UInt32": "<u4", "UInt64": "<u8",
            "UInt8": "<u1"}[el.get("type")]
    nc = int(el.get("NumberOfComponents", n_comp_default))
    if el.get("format", "ascii") == "ascii":
        a = np.array(el.text.split(), dtype=kind)
    else:
        raw = base64.b64decode("".join(el.text.split()))
        # en-tête : nombre d'octets qui suivent, sur 4 (UInt32) ou 8 (UInt64) octets
        hdr = 8 if len(raw) >= 8 and int(np.frombuffer(raw[:8], "<u8")[0]) == len(raw) - 8 else 4
        a = np.frombuffer(raw, dtype=kind, offset=hdr)
    return a.reshape(-1, nc) if nc > 1 else a


def read_vtp_lines(path: Path) -> tuple[np.ndarray, list[np.ndarray], np.ndarray]:
    """VTK XML PolyData : Points, Lines (connectivity, offsets) et le champ U aux points."""
    import xml.etree.ElementTree as ET

    piece = ET.parse(path).getroot().find("PolyData/Piece")
    pts = _vtp_array(piece.find("Points/DataArray"), 3).astype(float)
    arr = {d.get("Name"): d for d in piece.find("Lines").findall("DataArray")}
    conn, offs = _vtp_array(arr["connectivity"]), _vtp_array(arr["offsets"])
    starts = np.r_[0, offs[:-1]]
    lines = [conn[s:e] for s, e in zip(starts, offs)]
    U = None
    for d in piece.find("PointData").findall("DataArray"):
        if d.get("Name") == "U":
            U = _vtp_array(d, 3).astype(float)
    if U is None:
        raise SystemExit(f"champ U introuvable dans {path}")
    return pts, lines, U


def resample(p: np.ndarray, s: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    if d[-1] < step * 4:
        return p[:0], s[:0]
    t = np.arange(0, d[-1], step)
    return np.stack([np.interp(t, d, p[:, c]) for c in range(3)], 1), np.interp(t, d, s)


def read_raw_surface(case: Path, patch: str) -> tuple[np.ndarray, np.ndarray]:
    files = [f for f in case.glob("postProcessing/surfaces/*/**/*.raw") if patch in f.stem or f.parent.name == patch]
    if not files:
        raise SystemExit("pression de surface (.raw) introuvable")
    f = sorted(files)[-1]
    a = np.loadtxt(f, comments="#")
    return a[:, :3], a[:, 3]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--meta", type=Path, default=Path("cfd-out"))
    ap.add_argument("--prefix", default="cfd", help="préfixe des fichiers de sortie")
    ap.add_argument("--body", default="car", help="nom de la surface dans le fichier de sortie")
    ap.add_argument("--patch", help="patch OpenFOAM de la surface (par défaut : --body)")
    ap.add_argument("--step", type=float, default=STEP, help="pas de rééchantillonnage des lignes (m)")
    args = ap.parse_args()
    patch = args.patch or args.body
    from scipy.spatial import cKDTree

    case_info = json.loads((args.meta / "case.json").read_text())
    U = case_info["u_inf"]
    x_end = case_info.get("x_end", case_info["bbox"][1][0] + X_END)
    coeffs = read_coeffs(args.case)
    print(f"Cx = {coeffs['cd']:.4f} (écart-type des dernières itérations {coeffs['cd_std_last']:.4f}), "
          f"Cz = {coeffs['cl']:.4f}, {coeffs['iterations']} itérations")

    # lignes de courant : une ou plusieurs fonctions (streamLines, streamLinesCore…), dernier instant de chacune
    vtks = sorted(args.case.glob("postProcessing/**/streamLines*/*/*.vt[kp]"))
    print("lignes de courant :", [str(p.relative_to(args.case)) for p in vtks])
    if not vtks:
        raise SystemExit("aucun fichier de lignes de courant")
    last = {}
    for p in vtks:                                   # …/<fonction>/<instant>/<fichier>
        last[p.parent.parent] = p
    tracks, names = [], sorted(d.name for d in last)
    for d, p in sorted(last.items()):
        reader = read_vtp_lines if p.suffix == ".vtp" else read_vtk_lines
        pts, lines, Uv = reader(p)
        tracks += [(pts[idx], Uv[idx], names.index(d.name)) for idx in lines if len(idx) > 1]
    out_p, out_s, offsets, family = [], [], [0], []
    for p, u, fam in tracks:
        if (np.diff(p, axis=0) * u[1:]).sum() < 0:   # ligne suivie vers l'amont : on la remet dans le sens de l'air
            p, u = p[::-1], u[::-1]
        s = np.linalg.norm(u, axis=1) / U
        keep = p[:, 0] <= x_end
        if not keep.all():
            cut = int(np.argmin(keep))
            p, s = p[:cut], s[:cut]
        p, s = resample(p, s, args.step)
        if not len(p):
            continue
        for mirror in (1, -1):                       # demi-domaine : symétrie y → −y
            if mirror < 0 and p[:, 1].max() < 1e-3:
                continue
            out_p.append(p * [1, mirror, 1]); out_s.append(s)
            offsets.append(offsets[-1] + len(p))
            family.append(fam)
    P = np.concatenate(out_p).astype(np.float32)
    S = np.concatenate(out_s).astype(np.float16)

    # carrosserie : maillage de rendu + Cp au sommet (face d'échantillonnage la plus proche)
    rm = np.load(args.meta / "render_mesh.npz")
    v, f = rm["v"], rm["f"]
    fc, pk = read_raw_surface(args.case, patch)
    cp = pk / (0.5 * U * U)
    tree = cKDTree(fc)
    _, nn = tree.query(np.c_[v[:, 0], np.abs(v[:, 1]), v[:, 2]], k=4)
    cpv = cp[nn].mean(1).astype(np.float16)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{args.prefix}-lines.bin").write_bytes(P.tobytes() + S.tobytes())
    (args.out / f"{args.prefix}-{args.body}.bin").write_bytes(v.astype(np.float32).tobytes() + f.astype(np.uint32).tobytes()
                                           + cpv.tobytes())
    run = json.loads((args.case / "run.json").read_text()) if (args.case / "run.json").exists() else {}
    cells_txt = (args.case / "mesh_cells.txt").read_text() if (args.case / "mesh_cells.txt").exists() else ""
    m = re.search(r"cells:\s*(\d+)", cells_txt)
    meta = {
        "lines": {"count": len(offsets) - 1, "points": int(len(P)), "offsets": offsets, "step_m": args.step,
                  "families": names, "family": family},
        "body": {"vertices": int(len(v)), "faces": int(len(f))},
        "coeffs": coeffs, "cells_half_model": int(m.group(1)) if m else None,
        "case": case_info, "run": run,
        "speed_range": [float(S.min()), float(S.max())], "cp_range": [float(cpv.min()), float(cpv.max())],
        "geometry": case_info.get("geometry", "DrivAer (DrivAerML, run 1), N. Ashton et al., CC BY-SA 4.0"),
    }
    (args.out / f"{args.prefix}.json").write_text(json.dumps(meta))
    print(f"lignes : {meta['lines']['count']} ({len(P)} points) ; surface : {len(v)} sommets, {len(f)} faces ; "
          f"Cp {meta['cp_range']} ; mailles (demi-modèle) {meta['cells_half_model']}")
    for p in sorted(args.out.iterdir()):
        print(f"  {p.name}  {p.stat().st_size / 1e6:.2f} Mo")


if __name__ == "__main__":
    main()
