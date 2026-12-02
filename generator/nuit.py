"""Le calcul de la nuit : un vrai petit écoulement 2D, recalculé chaque nuit sur le runner.

Solveur Boltzmann sur réseau compilé de la bannière (generator/banner_lbm.py : D2Q9, BGK
régularisée, même schéma que flow.py, vérifié contre lui par tests/test_banner.py) : un profil
NACA 0012, Reynolds 600 sur la corde, en 2D. Le domaine fait 10 cordes de long et 8 de haut
(90 mailles par corde) pour limiter le blocage. L'incidence suit le jour : de 0° à 15° par pas
de 1°, puis on recommence (numéro du jour modulo 16).

Efforts : échange de quantité de mouvement sur les liaisons fluide → profil, à chaque pas.
Cz (portance) et Cx (traînée) sont rapportés à ½·ρ·U²·corde, en 2D. Moyenne :
- écoulement stationnaire : sur toute la fenêtre de mesure ;
- écoulement instationnaire (lâcher de tourbillons, détecté sur Cz) : sur un nombre entier de
  périodes de lâcher, mesurée par autocorrélation, en finissant à la fin de la fenêtre.

Sortie : data/nuit.json (date réelle de Paris, incidence, Cz, Cx, durée du calcul).
Le calcul tourne sur le runner GitHub (numba, 4 cœurs), jamais ailleurs.

Usage : python generator/nuit.py [--date AAAA-MM-JJ] [--alpha N] [--out data/nuit.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numba as nb
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import banner_lbm as lbm  # noqa: E402
import flow  # noqa: E402  (géométrie du profil et polygone)
from common import ROOT  # noqa: E402

TZ = ZoneInfo("Europe/Paris")
CHORD = 90                 # mailles par corde
NX, NY = 10 * CHORD, 8 * CHORD          # 10 cordes de long, 8 de haut
LE_X, LE_Y = 3 * CHORD, NY // 2         # bord d'attaque : 3 cordes de l'entrée, au milieu
U0 = 0.08
RE = 600
RAMP = 1500
SPIN = 20000               # pas de mise en régime (≈ 1,8 traversée du domaine)
MEASURE = 10000            # pas de la fenêtre de mesure
BUDGET = 225               # s : au-delà, le calcul échoue plutôt que de publier un résultat douteux
OPP = np.array([0, 3, 4, 1, 2, 7, 8, 5, 6])


def incidence(day: date) -> int:
    """0° à 15° par pas de 1°, puis on recommence."""
    return day.toordinal() % 16


@nb.njit(cache=True)
def _forces(g, ly, lx, lopp, lcx, lcy):
    """Effort par pas sur le profil : 2 · c_i · f_i, f_i = population arrivée (lue en f[OPP[i]])."""
    sx = sy = 0.0
    for n in range(len(ly)):
        v = 2.0 * g[lopp[n], ly[n], lx[n]]
        sx += lcx[n] * v
        sy += lcy[n] * v
    return sx, sy


def shedding_period(s: np.ndarray) -> tuple[float, float]:
    """Période (en pas) et force du pic d'autocorrélation (1 = périodique parfait).
    Premier maximum après le premier passage sous zéro, pic raffiné par une parabole."""
    s = s - s.mean()
    n = len(s)
    ac = np.correlate(s, s, "full")[n - 1:]
    ac = ac / np.arange(n, 0, -1)                 # non biaisée
    ac = ac / ac[0]
    neg = np.nonzero(ac < 0)[0]
    if len(neg) == 0:
        return 0.0, 0.0
    lo, hi = int(neg[0]), n // 2
    # premier maximum local net (les multiples de la période ressortent aussi, plus loin)
    cand = [l for l in range(max(lo, 1), min(hi, n - 1)) if ac[l] > 0.3 and ac[l] >= ac[l - 1] and ac[l] >= ac[l + 1]]
    if not cand:
        return 0.0, 0.0
    lag = cand[0]
    strength = float(ac[lag])
    y0, y1, y2 = ac[lag - 1:lag + 2]
    den = y0 - 2 * y1 + y2
    if den < 0:
        return lag + 0.5 * (y0 - y2) / den, strength
    return float(lag), strength


def compute(alpha: int, spin: int, measure: int) -> dict:
    # to_grid de flow.py lit ces constantes de module : on les règle pour notre grille
    flow.CHORD, flow.LE_X, flow.LE_Y = CHORD, LE_X, LE_Y
    poly = flow.to_grid(flow.naca_outline(flow.PROFILE), alpha)
    solid = flow.polygon_mask(poly, NX, NY)
    nu = U0 * CHORD / RE
    tau = 3 * nu + 0.5
    k = np.float32(1 - 1 / tau)

    f = np.empty((9, NY, NX), np.float32)
    g = np.empty_like(f)
    sy, sx = (a.astype(np.int64) for a in np.nonzero(solid))
    lbm._init(f, np.float32(0))
    g[:] = f

    # liaisons fluide → profil : cellule solide dont la voisine amont (selon c_i) est fluide
    ly, lx, lopp, lcx, lcy = [], [], [], [], []
    for i in range(1, 9):
        src_solid = np.roll(solid, (int(lbm.CY[i]), int(lbm.CX[i])), axis=(0, 1))
        yy, xx = np.nonzero(solid & ~src_solid)
        ly.append(yy); lx.append(xx)
        lopp.append(np.full(len(yy), OPP[i])); lcx.append(np.full(len(yy), int(lbm.CX[i])))
        lcy.append(np.full(len(yy), int(lbm.CY[i])))
    ly, lx, lopp, lcx, lcy = (np.concatenate(a).astype(np.int64) for a in (ly, lx, lopp, lcx, lcy))
    _forces(f, ly[:0], lx[:0], lopp[:0], lcx[:0], lcy[:0])     # compilation hors chronomètre
    w = np.zeros((9, 8, 8), np.float32)                          # idem pour le solveur
    lbm._init(w, np.float32(0))
    lbm._step(w, w.copy(), np.zeros((8, 8), bool), k, np.float32(0))
    lbm._bounds(w, np.zeros(0, np.int64), np.zeros(0, np.int64), np.float32(0))

    n = spin + measure
    fx, fy = np.empty(n), np.empty(n)
    t0 = time.perf_counter()
    for step in range(n):
        u_in = np.float32(U0 * min(1.0, step / RAMP))
        lbm._step(f, g, solid, k, u_in)
        lbm._bounds(g, sy, sx, u_in)
        f, g = g, f
        fx[step], fy[step] = _forces(f, ly, lx, lopp, lcx, lcy)
        if step % 500 == 0 and time.perf_counter() - t0 > BUDGET:
            raise SystemExit(f"calcul trop long ({time.perf_counter() - t0:.0f} s au pas {step}) : abandon")
    seconds = time.perf_counter() - t0
    if not np.isfinite(fx).all() or not np.isfinite(fy).all():
        raise SystemExit("le calcul a divergé (valeurs non finies)")
    q = 0.5 * U0 * U0 * CHORD                     # ρ = 1
    cx, cz = fx[spin:] / q, -fy[spin:] / q        # y vers le bas : la portance est −Fy

    period, strength = shedding_period(cz)
    unsteady = bool(cz.std() > 0.005 and strength > 0.5)
    if unsteady:
        kp = int(len(cz) // period)               # nombre entier de périodes, fin de fenêtre
        w_ = int(round(kp * period))
        cz_m, cx_m, window, periods = cz[-w_:].mean(), cx[-w_:].mean(), w_, kp
        h = int(round(max(kp // 2, 1) * period))   # dérive : premières contre dernières périodes
        drift_cz = float(cz[-h:].mean() - cz[-w_:-w_ + h].mean())
        drift_cx = float(cx[-h:].mean() - cx[-w_:-w_ + h].mean())
    else:
        cz_m, cx_m, window, periods = cz.mean(), cx.mean(), len(cz), 0
        half = len(cz) // 2
        drift_cz = float(cz[half:].mean() - cz[:half].mean())
        drift_cx = float(cx[half:].mean() - cx[:half].mean())
    return {"cx": float(cx_m), "cz": float(cz_m), "seconds": seconds, "tau": tau,
            "unsteady": unsteady, "period": float(period), "strength": float(strength),
            "periods": periods, "window": window, "cz_std": float(cz.std()),
            "drift_cz": drift_cz, "drift_cx": drift_cx}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    ap.add_argument("--alpha", type=int, help="essai : impose l'incidence (0 à 15)")
    ap.add_argument("--spin", type=int, default=SPIN)
    ap.add_argument("--measure", type=int, default=MEASURE)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "nuit.json")
    args = ap.parse_args()

    alpha = args.alpha if args.alpha is not None else incidence(args.date)
    print(f"NACA {flow.PROFILE}  α = {alpha}°  Re = {RE}  réseau {NX}×{NY}, corde {CHORD} mailles")
    r = compute(alpha, args.spin, args.measure)
    if not all(np.isfinite([r["cz"], r["cx"]])) or r["cx"] <= 0:
        raise SystemExit(f"résultat non physique : Cz={r['cz']}, Cx={r['cx']}")
    meta = {
        "date": args.date.isoformat(), "profile": f"NACA {flow.PROFILE}", "alpha_deg": alpha,
        "cz": round(r["cz"], 3) + 0.0, "cx": round(r["cx"], 4), "reynolds": RE, "lattice": "D2Q9",
        "grid": [NX, NY], "chord_cells": CHORD, "steps": args.spin + args.measure,
        "measure_steps": args.measure, "unsteady": r["unsteady"],
        "shedding_period_steps": round(r["period"], 1) if r["unsteady"] else None,
        "periods_averaged": r["periods"], "window_steps": r["window"],
        "tau": round(r["tau"], 4), "seconds": round(r["seconds"], 1),
    }
    args.out.parent.mkdir(exist_ok=True)
    args.out.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))
    print(f"DIAG alpha={alpha} strength={r['strength']:.2f} cz_std={r['cz_std']:.4f} drift_cz={r['drift_cz']:.4f} drift_cx={r['drift_cx']:.4f}")


if __name__ == "__main__":
    main()
