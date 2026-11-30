"""Solveur Boltzmann sur réseau de la bannière, compilé (numba) et parallèle.

Même schéma que `LBM` de flow.py (D2Q9, BGK régularisée, rebond sur les obstacles, entrée Zou-He,
sortie à gradient nul, haut et bas à l'équilibre amont), écrit en une seule passe par pas : chaque
maille est collisionnée puis ses neuf populations sont poussées chez ses voisines (une écriture par
destination, donc sans conflit entre fils). Le solveur numpy de flow.py sert de référence
(tests/test_banner.py compare les deux sur une petite grille).

C'est ce qui permet de calculer des lettres de plusieurs dizaines de mailles d'épaisseur sur GitHub
Actions (4 cœurs) : le solveur numpy y serait ~30 fois plus lent. Il ne tourne jamais sur un portable.
"""

from __future__ import annotations

import time

import numba as nb
import numpy as np

CX = np.array([0, 1, 0, -1, 0, 1, -1, -1, 1], np.int64)
CY = np.array([0, 0, 1, 0, -1, 1, 1, -1, -1], np.int64)
W9 = np.array([4 / 9] + [1 / 9] * 4 + [1 / 36] * 4, np.float32)


@nb.njit(parallel=True, fastmath=True, cache=True)
def _step(f, g, solid, k, u_in):
    """Un pas : collision (BGK régularisée) puis propagation de f vers g. k = 1 − 1/τ."""
    _, ny, nx = f.shape
    w0, w1, w5 = np.float32(4 / 9), np.float32(1 / 9), np.float32(1 / 36)
    for y in nb.prange(ny):
        for x in range(nx):
            f0, f1, f2, f3, f4 = f[0, y, x], f[1, y, x], f[2, y, x], f[3, y, x], f[4, y, x]
            f5, f6, f7, f8 = f[5, y, x], f[6, y, x], f[7, y, x], f[8, y, x]
            if solid[y, x]:
                p0, p1, p2, p3, p4, p5, p6, p7, p8 = f0, f1, f2, f3, f4, f5, f6, f7, f8
            else:
                rho = f0 + f1 + f2 + f3 + f4 + f5 + f6 + f7 + f8
                ux = (f1 + f5 + f8 - f3 - f6 - f7) / rho
                uy = (f2 + f5 + f6 - f4 - f7 - f8) / rho
                base = np.float32(1.0) - np.float32(1.5) * (ux * ux + uy * uy)
                r0, r1, r5 = w0 * rho, w1 * rho, w5 * rho
                e0 = r0 * base
                c1, c2, c3, c4 = np.float32(3) * ux, np.float32(3) * uy, -np.float32(3) * ux, -np.float32(3) * uy
                c5, c6, c7, c8 = c1 + c2, c3 + c2, c3 + c4, c1 + c4
                h = np.float32(0.5)
                e1 = r1 * (base + c1 + h * c1 * c1)
                e2 = r1 * (base + c2 + h * c2 * c2)
                e3 = r1 * (base + c3 + h * c3 * c3)
                e4 = r1 * (base + c4 + h * c4 * c4)
                e5 = r5 * (base + c5 + h * c5 * c5)
                e6 = r5 * (base + c6 + h * c6 * c6)
                e7 = r5 * (base + c7 + h * c7 * c7)
                e8 = r5 * (base + c8 + h * c8 * c8)
                n1, n2, n3, n4 = f1 - e1, f2 - e2, f3 - e3, f4 - e4
                n5, n6, n7, n8 = f5 - e5, f6 - e6, f7 - e7, f8 - e8
                pxx = n1 + n3 + n5 + n6 + n7 + n8
                pyy = n2 + n4 + n5 + n6 + n7 + n8
                pxy = n5 - n6 + n7 - n8
                a = k * np.float32(4.5)
                # w_i · 4,5 · (c² − 1/3) pour les neuf directions, déjà × (1 − 1/τ)
                qx0, qy0 = a * w0 * np.float32(-1 / 3), a * w0 * np.float32(-1 / 3)
                qxa, qya = a * w1 * np.float32(2 / 3), a * w1 * np.float32(-1 / 3)    # directions 1, 3 (c = ±x)
                qxb, qyb = a * w1 * np.float32(-1 / 3), a * w1 * np.float32(2 / 3)    # directions 2, 4 (c = ±y)
                qd = a * w5 * np.float32(2 / 3)                                       # diagonales : c² − 1/3 = 2/3
                qxy = k * np.float32(9.0) * w5                                        # w_i · 9 · cx · cy
                p0 = e0 + qx0 * pxx + qy0 * pyy
                p1 = e1 + qxa * pxx + qya * pyy
                p3 = e3 + qxa * pxx + qya * pyy
                p2 = e2 + qxb * pxx + qyb * pyy
                p4 = e4 + qxb * pxx + qyb * pyy
                p5 = e5 + qd * (pxx + pyy) + qxy * pxy
                p6 = e6 + qd * (pxx + pyy) - qxy * pxy
                p7 = e7 + qd * (pxx + pyy) + qxy * pxy
                p8 = e8 + qd * (pxx + pyy) - qxy * pxy
            g[0, y, x] = p0
            xp, xm = x + 1 < nx, x > 0
            yp, ym = y + 1 < ny, y > 0
            if xp:
                g[1, y, x + 1] = p1
            if yp:
                g[2, y + 1, x] = p2
            if xm:
                g[3, y, x - 1] = p3
            if ym:
                g[4, y - 1, x] = p4
            if xp and yp:
                g[5, y + 1, x + 1] = p5
            if xm and yp:
                g[6, y + 1, x - 1] = p6
            if xm and ym:
                g[7, y - 1, x - 1] = p7
            if xp and ym:
                g[8, y - 1, x + 1] = p8


@nb.njit(parallel=True, cache=True)
def _bounds(g, sy, sx, u_in):
    """Rebond sur les obstacles, entrée Zou-He, sortie libre, haut et bas à l'équilibre amont."""
    _, ny, nx = g.shape
    for n in nb.prange(len(sy)):
        y, x = sy[n], sx[n]
        for a, b in ((1, 3), (2, 4), (5, 7), (6, 8)):
            t = g[a, y, x]
            g[a, y, x] = g[b, y, x]
            g[b, y, x] = t
    for y in nb.prange(ny):
        c0, c2, c3, c4, c6, c7 = g[0, y, 0], g[2, y, 0], g[3, y, 0], g[4, y, 0], g[6, y, 0], g[7, y, 0]
        r = (c0 + c2 + c4 + np.float32(2) * (c3 + c6 + c7)) / (np.float32(1) - u_in)
        g[1, y, 0] = c3 + np.float32(2 / 3) * r * u_in
        g[5, y, 0] = c7 - np.float32(0.5) * (c2 - c4) + r * u_in / np.float32(6)
        g[8, y, 0] = c6 + np.float32(0.5) * (c2 - c4) + r * u_in / np.float32(6)
        g[3, y, nx - 1] = g[3, y, nx - 2]
        g[6, y, nx - 1] = g[6, y, nx - 2]
        g[7, y, nx - 1] = g[7, y, nx - 2]
    base = np.float32(1.0) - np.float32(1.5) * u_in * u_in
    for x in nb.prange(nx):
        for row in (0, ny - 1):
            g[0, row, x] = np.float32(4 / 9) * base
            for i in range(1, 9):
                cu = np.float32(3) * u_in * CX[i]
                w = np.float32(1 / 9) if i < 5 else np.float32(1 / 36)
                g[i, row, x] = w * (base + cu + np.float32(0.5) * cu * cu)


@nb.njit(parallel=True, cache=True)
def _init(f, u_in):
    _, ny, nx = f.shape
    base = np.float32(1.0) - np.float32(1.5) * u_in * u_in
    for y in nb.prange(ny):
        for x in range(nx):
            f[0, y, x] = np.float32(4 / 9) * base
            for i in range(1, 9):
                cu = np.float32(3) * u_in * CX[i]
                w = np.float32(1 / 9) if i < 5 else np.float32(1 / 36)
                f[i, y, x] = w * (base + cu + np.float32(0.5) * cu * cu)


@nb.njit(parallel=True, cache=True)
def _accumulate(f, sx_sum, sy_sum):
    """Ajoute la vitesse de chaque maille aux sommes de la moyenne temporelle (float64)."""
    _, ny, nx = f.shape
    for y in nb.prange(ny):
        for x in range(nx):
            rho = f[0, y, x] + f[1, y, x] + f[2, y, x] + f[3, y, x] + f[4, y, x] + f[5, y, x] + f[6, y, x] + f[7, y, x] + f[8, y, x]
            sx_sum[y, x] += (f[1, y, x] + f[5, y, x] + f[8, y, x] - f[3, y, x] - f[6, y, x] - f[7, y, x]) / rho
            sy_sum[y, x] += (f[2, y, x] + f[5, y, x] + f[6, y, x] - f[4, y, x] - f[7, y, x] - f[8, y, x]) / rho


def solve(solid: np.ndarray, u0: float, nu: float, steps: int, ramp: int, report=None,
          avg_from: int | None = None, avg_every: int = 20, mean: dict | None = None):
    """Champ (ux, uy, en unités du réseau) après `steps` pas. Retourne aussi τ et la durée du calcul (s).

    Avec `avg_from` et un dictionnaire `mean` : la vitesse est aussi moyennée dans le temps, de ce pas
    jusqu'au dernier (un échantillon tous les `avg_every` pas) ; `mean` reçoit ux, uy et le nombre
    d'échantillons. Le sillage oscillant devient son écoulement moyen ; les tourbillons qui restent en
    place (creux des lettres, bulle derrière le mot) y restent."""
    ny, nx = solid.shape
    tau = 3 * nu + 0.5
    k = np.float32(1 - 1 / tau)
    f = np.empty((9, ny, nx), np.float32)
    g = np.empty_like(f)
    sy, sx = np.nonzero(solid)
    sy, sx = sy.astype(np.int64), sx.astype(np.int64)
    _init(f, np.float32(0))
    g[:] = f
    # compilation (une fois, hors chronomètre) sur une grille minuscule
    w = np.zeros((9, 8, 8), np.float32)
    _init(w, np.float32(0))
    _step(w, w.copy(), np.zeros((8, 8), bool), k, np.float32(0))
    _bounds(w, np.zeros(0, np.int64), np.zeros(0, np.int64), np.float32(0))
    averaging = avg_from is not None and mean is not None
    if averaging:
        sx_sum, sy_sum, n_avg = np.zeros((ny, nx)), np.zeros((ny, nx)), 0
        _accumulate(w, np.zeros((8, 8)), np.zeros((8, 8)))
    t0 = time.perf_counter()
    for n in range(steps):
        u_in = np.float32(u0 * min(1.0, n / ramp))
        _step(f, g, solid, k, u_in)
        _bounds(g, sy, sx, u_in)
        f, g = g, f
        if averaging and n + 1 >= avg_from and (n + 1 - avg_from) % avg_every == 0:
            _accumulate(f, sx_sum, sy_sum)
            n_avg += 1
        if report and n and n % 2000 == 0:
            report(n, time.perf_counter() - t0)
    secs = time.perf_counter() - t0
    rho = f.sum(0)
    ux = (f[1] + f[5] + f[8] - f[3] - f[6] - f[7]) / rho
    uy = (f[2] + f[5] + f[6] - f[4] - f[7] - f[8]) / rho
    ux, uy = ux.astype(np.float64), uy.astype(np.float64)
    ux[solid] = uy[solid] = 0
    if averaging:
        mx, my = sx_sum / max(n_avg, 1), sy_sum / max(n_avg, 1)
        mx[solid] = my[solid] = 0
        mean.update(ux=mx, uy=my, samples=n_avg, avg_from=avg_from, avg_every=avg_every)
    return ux, uy, tau, secs
