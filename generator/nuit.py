"""Le calcul de la nuit : un vrai petit écoulement 2D, recalculé chaque nuit sur le runner.

Même solveur que generator/flow.py (Boltzmann sur réseau D2Q9, BGK régularisée), sur une
grille plus petite : un profil NACA 0012, Reynolds 600 sur la corde. L'incidence suit le
jour : de 0° à 15° par pas de 1°, puis on recommence (numéro du jour modulo 16). Les efforts
viennent de l'échange de quantité de mouvement sur les liaisons fluide → profil, moyennés sur
la fin du calcul (le sillage peut lâcher des tourbillons à forte incidence).

Cz (portance) et Cx (traînée) sont rapportés à ½·ρ·U²·corde, en 2D.

Sortie : data/nuit.json (date réelle de Paris, incidence, Cz, Cx, durée du calcul).
Le calcul tourne sur le runner GitHub (moins de 5 min), jamais ailleurs.

Usage : python generator/nuit.py [--date AAAA-MM-JJ] [--out data/nuit.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flow  # noqa: E402
from common import ROOT  # noqa: E402

NX, NY = 520, 220          # mailles
CHORD = 90                 # corde, en mailles
LE_X, LE_Y = 130, 100      # bord d'attaque (colonne, ligne ; y vers le bas)
U0 = flow.U0
RE = flow.RE
SPIN = 14000               # pas de mise en régime (≈ 2 traversées du domaine + rampe de 1 500 pas)
MEASURE = 4000             # pas moyennés pour Cz et Cx
BUDGET = 270               # s : au-delà, le calcul échoue plutôt que de publier un résultat douteux


def incidence(day: date) -> int:
    """0° à 15° par pas de 1°, puis on recommence."""
    return day.toordinal() % 16


def compute(alpha: int) -> dict:
    # to_grid de flow.py lit ces constantes de module : on les règle pour notre grille
    flow.CHORD, flow.LE_X, flow.LE_Y = CHORD, LE_X, LE_Y
    poly = flow.to_grid(flow.naca_outline(flow.PROFILE), alpha)
    solid = flow.polygon_mask(poly, NX, NY)
    sim = flow.LBM(solid, U0, U0 * CHORD / RE)

    # liaisons fluide → profil : cellule solide dont la voisine amont (selon c_i) est fluide
    links = []
    for i in range(1, 9):
        src_solid = np.roll(solid, (int(flow.CY[i]), int(flow.CX[i])), axis=(0, 1))
        links.append((i, np.nonzero(solid & ~src_solid)))

    t0 = time.perf_counter()
    fx = fy = 0.0
    for k in range(SPIN + MEASURE):
        sim.step()
        if k >= SPIN:
            # après le pas, la population arrivée f_i sur une cellule solide a été renvoyée en
            # sens opposé : elle est lue en f[OPP[i]]. L'effort par pas est 2 · c_i · f_i.
            for i, idx in links:
                s = float(sim.f[flow.OPP[i]][idx].sum())
                fx += 2 * int(flow.CX[i]) * s
                fy += 2 * int(flow.CY[i]) * s
        if k % 1000 == 0 and time.perf_counter() - t0 > BUDGET:
            raise SystemExit(f"calcul trop long ({time.perf_counter() - t0:.0f} s au pas {k}) : abandon")
    seconds = time.perf_counter() - t0
    q = 0.5 * U0 * U0 * CHORD                     # ρ = 1
    fx, fy = fx / MEASURE, fy / MEASURE
    return {"cx": fx / q, "cz": -fy / q,            # y vers le bas : la portance est −Fy
            "seconds": seconds, "tau": sim.tau}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat, default=datetime.now(flow.TZ).date())
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "nuit.json")
    args = ap.parse_args()

    alpha = incidence(args.date)
    print(f"NACA {flow.PROFILE}  α = {alpha}°  Re = {RE}  réseau {NX}×{NY}, corde {CHORD} mailles")
    r = compute(alpha)
    meta = {
        "date": args.date.isoformat(), "profile": f"NACA {flow.PROFILE}", "alpha_deg": alpha,
        "cz": round(r["cz"], 3), "cx": round(r["cx"], 4), "reynolds": RE, "lattice": "D2Q9",
        "grid": [NX, NY], "chord_cells": CHORD, "steps": SPIN + MEASURE, "measured_steps": MEASURE,
        "tau": round(r["tau"], 4), "seconds": round(r["seconds"], 1),
    }
    if not all(np.isfinite([r["cz"], r["cx"]])) or r["cx"] <= 0:
        raise SystemExit(f"résultat non physique : Cz={r['cz']}, Cx={r['cx']}")
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
