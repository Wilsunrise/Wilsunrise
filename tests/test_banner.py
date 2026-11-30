"""Vérifie le solveur compilé de la bannière contre le solveur numpy de référence (flow.py).

Petite grille (160 × 48), 1700 pas : quelques secondes. Le calcul de la bannière elle-même
(des millions de mailles) tourne sur GitHub Actions, jamais ici.

Usage : python tests/test_banner.py   (code de sortie 1 en cas d'écart)
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "generator"))
from banner_lbm import solve  # noqa: E402
from flow import LBM  # noqa: E402


def main() -> int:
    ny, nx, steps, ramp, u0, nu = 48, 160, 1700, 1500, 0.08, 0.02   # rampe de la référence : 1500 pas
    solid = np.zeros((ny, nx), bool)
    solid[16:32, 40:52] = True
    solid[10:14, 70:90] = True
    mean: dict = {}
    ux, uy, tau, _ = solve(solid, u0, nu, steps, ramp, avg_from=steps, mean=mean)
    # moyenne réduite au dernier pas : elle doit redonner le champ instantané
    avg_ok = mean["samples"] == 1 and np.abs(mean["ux"] - ux).max() < 1e-6 and np.abs(mean["uy"] - uy).max() < 1e-6
    print(f"moyenne temporelle (1 échantillon) : {'identique au dernier pas' if avg_ok else 'ÉCART'}")

    sim = LBM(solid, u0, nu)
    for _ in range(steps):
        sim.step()
    _, rx, ry = sim.macro()
    rx, ry = rx.astype(float), ry.astype(float)
    rx[solid] = ry[solid] = 0
    return 0 if _compare(ux, uy, rx, ry, tau, sim.tau) and avg_ok else 1


def _compare(ux, uy, rx, ry, tau, tau_ref) -> bool:
    ok = abs(tau - tau_ref) < 1e-12
    print(f"tau {tau:.4f} (référence {tau_ref:.4f})")
    ok &= bool(np.isfinite(ux).all() and np.isfinite(uy).all())
    print(f"vitesse max {np.abs(ux).max():.4f}, écart max à la référence : ux {np.abs(ux - rx).max():.2e}, uy {np.abs(uy - ry).max():.2e}")
    return ok and np.abs(ux - rx).max() < 2e-4 and np.abs(uy - ry).max() < 2e-4


if __name__ == "__main__":
    sys.exit(main())
