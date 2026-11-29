"""Capsule en rentrée atmosphérique : Euler 2D compressible, rendu en strioscopie.

Simulation réelle, recalculée chaque nuit (GitHub Actions), numpy seul :
- équations d'Euler 2D, gaz parfait (γ = 1,4), volumes finis sur maillage cartésien ;
- flux HLLC (Toro), remplacé par HLL dans les mailles voisines d'un choc fort, le remède
  classique au « carbuncle » qui déforme le choc détaché au nez sur maillage aligné ;
- reconstruction MUSCL des variables primitives, limiteur de van Leer, retour à l'ordre 1
  sur une face si la reconstruction donne une densité ou une pression négative ;
- Runge-Kutta SSP d'ordre 3 (Shu-Osher), pas de temps CFL 0,45 ;
- capsule par frontière immergée à cellules fantômes : chaque cellule fantôme reçoit l'état
  interpolé à son image miroir par rapport à la paroi, vitesse normale inversée (glissement) ;
- section plane (2D, pas axisymétrique) d'une capsule de forme type Apollo : bouclier en
  calotte sphérique (rayon 1,2 D), épaulement torique (0,05 D), arrière conique à 33° ;
- Mach et incidence tirés de la date ;
- validation : distance de détachement du choc sur un cylindre au même Mach, comparée à la
  corrélation de Billig (1967), Δ/R = 0,386 exp(4,67/M²), sur deux maillages.

Rendu : strioscopie numérique (|∇ρ|) en tons dorés, température du gaz de choc près du
bouclier en orange, capsule dessinée comme un plan coté, légende IBM Plex Mono.
Sorties : assets/reentry-{light,dark}.webp, data/reentry.json.

Usage : python generator/reentry.py [--date AAAA-MM-JJ] [--bench N] [--trial] [--out DIR]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, FONTS, PALETTE, ROOT, sheet_no  # noqa: E402
from flow import WebPStream, durations, hex_rgb, peak_mb, polygon_mask  # noqa: E402

TZ = ZoneInfo("Europe/Paris")
GAMMA = 1.4
F32 = np.float32

# --------------------------------------------------------------------------- paramètres du jour


def _h(day: date, salt: str) -> int:
    return int(hashlib.sha256(f"{day.isoformat()}/{salt}".encode()).hexdigest(), 16)


def mach(day: date) -> float:
    """Mach du jour, entre 6,0 et 10,0, déterministe (empreinte de la date)."""
    return 6.0 + (_h(day, "mach") % 401) / 100


def incidence(day: date) -> float:
    """Incidence du jour, entre 2,0° et 8,0°."""
    return 2.0 + (_h(day, "incidence") % 601) / 100


# --------------------------------------------------------------------------- géométrie

RN, RS, CONE, RB = 1.2, 0.05, 33.0, 0.12   # en diamètres : nez, épaulement, demi-angle, culot


def capsule_outline(n_shield: int = 60, n_shoulder: int = 16) -> np.ndarray:
    """Section d'une capsule type Apollo, diamètre 1, nez à l'origine, axe vers +x, y vers le
    haut. Contour fermé : bouclier, épaulement, cône arrière, culot plat."""
    phi = math.asin((0.5 - RS) / (RN - RS))               # demi-ouverture de la calotte
    t = np.linspace(0, phi, n_shield)
    shield = np.stack([RN - RN * np.cos(t), RN * np.sin(t)], 1)
    cs = np.array([RN - (RN - RS) * math.cos(phi), (RN - RS) * math.sin(phi)])
    b = np.radians(np.linspace(180 - math.degrees(phi), 90 - CONE, n_shoulder))
    shoulder = cs + RS * np.stack([np.cos(b), np.sin(b)], 1)
    p1 = shoulder[-1]
    c = math.radians(CONE)
    p2 = p1 + (p1[1] - RB) / math.sin(c) * np.array([math.cos(c), -math.sin(c)])
    upper = np.concatenate([shield, shoulder[1:], p2[None]])
    lower = upper[::-1] * np.array([1, -1])
    return np.concatenate([upper, lower[:-1]])


def place(pts: np.ndarray, alpha: float, origin: tuple[float, float], scale: float) -> np.ndarray:
    """Coordonnées corps → mailles (y vers le bas), axe tourné de `alpha` (culot vers le haut)."""
    a = math.radians(alpha)
    x, y = pts[:, 0], pts[:, 1]
    xr, yr = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return np.stack([origin[0] + xr * scale, origin[1] - yr * scale], 1)


def circle(r: float, c: tuple[float, float], n: int = 720) -> np.ndarray:
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)], 1)


def closest_on_polygon(poly: np.ndarray, px: np.ndarray, py: np.ndarray):
    """Point le plus proche du contour pour chaque (px, py), et normale sortante du segment."""
    a, b = poly, np.roll(poly, -1, 0)
    best = np.full(px.shape, np.inf)
    cx, cy, nx, ny = (np.zeros_like(px) for _ in range(4))
    area = 0.5 * np.sum(a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1])   # signe : sens du contour
    for (ax, ay), (bx, by) in zip(a, b):
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 == 0:
            continue
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / L2, 0, 1)
        qx, qy = ax + t * dx, ay + t * dy
        d = (px - qx) ** 2 + (py - qy) ** 2
        m = d < best
        best = np.where(m, d, best)
        cx, cy = np.where(m, qx, cx), np.where(m, qy, cy)
        L = math.sqrt(L2)
        sx, sy = (dy / L, -dx / L) if area > 0 else (-dy / L, dx / L)   # normale sortante
        nx, ny = np.where(m, sx, nx), np.where(m, sy, ny)
    return cx, cy, nx, ny


# --------------------------------------------------------------------------- solveur

G = 2   # couches de cellules fantômes du domaine (MUSCL)


def vanleer(a, b):
    return (a * np.abs(b) + np.abs(a) * b) / (np.abs(a) + np.abs(b) + F32(1e-12))


def riemann(rL, nL, tL, pL, rR, nR, tR, pR, hll):
    """Flux HLLC (Toro) suivant la normale ; HLL là où `hll` est vrai. Composantes :
    masse, quantité de mouvement normale, tangentielle, énergie."""
    g1 = F32(GAMMA - 1)
    cL, cR = np.sqrt(F32(GAMMA) * pL / rL), np.sqrt(F32(GAMMA) * pR / rR)
    EL = pL / g1 + F32(0.5) * rL * (nL * nL + tL * tL)
    ER = pR / g1 + F32(0.5) * rR * (nR * nR + tR * tR)
    SL = np.minimum(nL - cL, nR - cR)
    SR = np.maximum(nL + cL, nR + cR)
    mL, mR = rL * nL, rR * nR
    FL = (mL, mL * nL + pL, mL * tL, nL * (EL + pL))
    FR = (mR, mR * nR + pR, mR * tR, nR * (ER + pR))
    UL = (rL, mL, rL * tL, EL)
    UR = (rR, mR, rR * tR, ER)
    aL, aR = rL * (SL - nL), rR * (SR - nR)
    Ss = (pR - pL + mL * (SL - nL) - mR * (SR - nR)) / (aL - aR)
    kL, kR = aL / (SL - Ss), aR / (SR - Ss)
    UsL = (kL, kL * Ss, kL * tL, kL * (EL / rL + (Ss - nL) * (Ss + pL / aL)))
    UsR = (kR, kR * Ss, kR * tR, kR * (ER / rR + (Ss - nR) * (Ss + pR / aR)))
    sl, sr = np.minimum(SL, 0), np.maximum(SR, 0)
    inv = 1 / (sr - sl)
    out = []
    for q in range(4):
        hllc = np.where(SL >= 0, FL[q], np.where(Ss >= 0, FL[q] + SL * (UsL[q] - UL[q]),
                        np.where(SR > 0, FR[q] + SR * (UsR[q] - UR[q]), FR[q])))
        f_hll = (sr * FL[q] - sl * FR[q] + sl * sr * (UR[q] - UL[q])) * inv
        out.append(np.where(hll, f_hll, hllc))
    return out


class Euler2D:
    """Euler 2D sur maillage cartésien uniforme de pas h, corps immergé `poly` (en mailles).

    Tableaux complétés de G couches fantômes : U[4, ny+2G, nx+2G] (ρ, ρu, ρv, E), avec y vers
    le bas (ligne 0 en haut). Écoulement amont horizontal, de gauche à droite."""

    CFL = 0.45
    SHOCK_RATIO = 3.0       # rapport des pressions voisines au-delà duquel on passe en HLL

    def __init__(self, nx: int, ny: int, h: float, poly: np.ndarray, M: float):
        self.nx, self.ny, self.h, self.M = nx, ny, F32(h), M
        self.poly = poly
        self.solid = polygon_mask(poly, nx, ny)
        self.winf = np.array([1.0, M, 0.0, 1 / GAMMA], F32)          # ρ, u, v, p (c∞ = 1)
        self.U = np.empty((4, ny + 2 * G, nx + 2 * G), F32)
        self.set_prim(np.broadcast_to(self.winf[:, None, None], (4, ny, nx)))
        self.t, self.steps = 0.0, 0
        self.floors = 0
        self._ghost_setup()

    # état
    def set_prim(self, W: np.ndarray) -> None:
        r, u, v, p = W
        I = self.U[:, G:-G, G:-G]
        I[0], I[1], I[2] = r, r * u, r * v
        I[3] = p / (GAMMA - 1) + 0.5 * r * (u * u + v * v)

    def prim(self, U: np.ndarray) -> np.ndarray:
        r = U[0]
        u, v = U[1] / r, U[2] / r
        p = F32(GAMMA - 1) * (U[3] - F32(0.5) * r * (u * u + v * v))
        return np.stack([r, u, v, p])

    def interior_prim(self) -> np.ndarray:
        return self.prim(self.U[:, G:-G, G:-G])

    # frontière immergée
    def _ghost_setup(self) -> None:
        ny, nx = self.ny, self.nx
        fluid = ~self.solid
        near = np.zeros_like(fluid)
        for k in range(1, G + 1):            # solides atteints par un pochoir MUSCL depuis le fluide
            near[:, k:] |= fluid[:, :-k]; near[:, :-k] |= fluid[:, k:]
            near[k:, :] |= fluid[:-k, :]; near[:-k, :] |= fluid[k:, :]
        gy, gx = np.nonzero(self.solid & near)
        px, py = gx.astype(np.float64), gy.astype(np.float64)
        cx, cy, nxv, nyv = closest_on_polygon(self.poly, px, py)
        ix, iy = 2 * cx - px, 2 * cy - py                         # image miroir
        x0, y0 = np.floor(ix).astype(int), np.floor(iy).astype(int)
        fx, fy = ix - x0, iy - y0
        idx, wts = [], []
        for dx, dy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
            xx, yy = np.clip(x0 + dx, 0, nx - 1), np.clip(y0 + dy, 0, ny - 1)
            ok = fluid[yy, xx]
            idx.append((yy + G) * (nx + 2 * G) + (xx + G))
            wts.append(np.where(ok, w, 0.0))
        idx, wts = np.stack(idx), np.stack(wts)
        s = wts.sum(0)
        lone = s < 1e-3                                              # image entourée de solide
        if lone.any():
            fy_, fx_ = np.nonzero(fluid)
            for j in np.nonzero(lone)[0]:
                k = np.argmin((fx_ - ix[j]) ** 2 + (fy_ - iy[j]) ** 2)
                idx[:, j] = (fy_[k] + G) * (nx + 2 * G) + fx_[k] + G
                wts[:, j] = [1, 0, 0, 0]
            s = wts.sum(0)
        self.g_idx = ((gy + G) * (nx + 2 * G) + gx + G)
        self.i_idx, self.i_w = idx, (wts / s).astype(F32)
        self.g_n = np.stack([nxv, nyv]).astype(F32)
        self.fluid_i = fluid

    def fill_ghosts(self, W: np.ndarray) -> None:
        W[:, :, :G] = self.winf[:, None, None]                            # entrée supersonique
        W[:, :, -G:] = W[:, :, -G - 1:-G]                                 # sorties : gradient nul
        W[:, :G, :] = W[:, G:G + 1, :]
        W[:, -G:, :] = W[:, -G - 1:-G, :]
        Wf = W.reshape(4, -1)
        Wi = (Wf[:, self.i_idx] * self.i_w).sum(1)                        # état à l'image miroir
        un = Wi[1] * self.g_n[0] + Wi[2] * self.g_n[1]
        Wi[1] -= 2 * un * self.g_n[0]
        Wi[2] -= 2 * un * self.g_n[1]
        Wf[:, self.g_idx] = Wi

    # schéma
    def _shock_flags(self, p: np.ndarray) -> np.ndarray:
        """Mailles voisines d'un choc fort (rapport de pression > SHOCK_RATIO sur 3 × 3)."""
        hi, lo = p[1:-1, 1:-1].copy(), p[1:-1, 1:-1].copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                s = p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx]
                np.maximum(hi, s, out=hi); np.minimum(lo, s, out=lo)
        f = np.zeros(p.shape, bool)
        f[1:-1, 1:-1] = hi > self.SHOCK_RATIO * lo
        return f

    def _faces(self, W, axis):
        """États gauche/droite MUSCL sur les faces normales à `axis` (2 = x, 1 = y)."""
        n = W.shape[axis]
        sl = lambda a, b: (slice(None),) + ((slice(None), slice(a, b)) if axis == 2 else (slice(a, b), slice(None)))
        d = np.diff(W, axis=axis)
        s = vanleer(d[sl(0, n - 2)], d[sl(1, n - 1)])        # pentes des cellules 1 … n−2
        WL = W[sl(1, n - 2)] + F32(0.5) * s[sl(0, n - 3)]
        WR = W[sl(2, n - 1)] - F32(0.5) * s[sl(1, n - 2)]
        bad = (WL[0] <= 0) | (WL[3] <= 0) | (WR[0] <= 0) | (WR[3] <= 0)
        if bad.any():
            WL = np.where(bad, W[sl(1, n - 2)], WL)
            WR = np.where(bad, W[sl(2, n - 1)], WR)
        return WL, WR

    def rhs(self, U: np.ndarray) -> np.ndarray:
        W = self.prim(U)
        self.fill_ghosts(W)
        flag = self._shock_flags(W[3])
        h = self.h
        # flux en x : lignes intérieures, faces entre les cellules 1|2 … nx+1|nx+2
        Wx = W[:, G:-G, :]
        WL, WR = self._faces(Wx, 2)
        fx = flag[G:-G, 1:-2] | flag[G:-G, 2:-1]
        Fm, Fn, Ft, Fe = riemann(WL[0], WL[1], WL[2], WL[3], WR[0], WR[1], WR[2], WR[3], fx)
        F = np.stack([Fm, Fn, Ft, Fe])
        dU = -(F[:, :, 1:] - F[:, :, :-1]) / h
        # flux en y : colonnes intérieures (normale = v, tangente = u)
        Wy = W[:, :, G:-G]
        WL, WR = self._faces(Wy, 1)
        fy = flag[1:-2, G:-G] | flag[2:-1, G:-G]
        Fm, Fn, Ft, Fe = riemann(WL[0], WL[2], WL[1], WL[3], WR[0], WR[2], WR[1], WR[3], fy)
        Fy = np.stack([Fm, Ft, Fn, Fe])
        dU -= (Fy[:, 1:, :] - Fy[:, :-1, :]) / h
        dU[:, self.solid] = 0
        return dU

    def dt_max(self) -> float:
        W = self.interior_prim()
        c = np.sqrt(GAMMA * W[3] / W[0])
        s = (np.abs(W[1]) + np.abs(W[2]) + 2 * c)[self.fluid_i]
        return float(self.CFL * self.h / s.max())

    def _floor(self, U: np.ndarray) -> None:
        I = U[:, G:-G, G:-G]
        r = I[0]
        e = I[3] - 0.5 * (I[1] ** 2 + I[2] ** 2) / r
        bad = (r < 1e-4) | (e < 1e-5)
        if bad.any():
            self.floors += int(bad.sum())
            r2 = np.maximum(r, 1e-4)
            I[1] *= r2 / r; I[2] *= r2 / r; I[0] = r2
            e = I[3] - 0.5 * (I[1] ** 2 + I[2] ** 2) / I[0]
            I[3] += np.maximum(1e-5 - e, 0)

    def step(self, dt_cap: float = math.inf) -> float:
        """Un pas SSP-RK3 (Shu-Osher)."""
        dt = min(self.dt_max(), dt_cap)
        U0 = self.U
        I = (slice(None), slice(G, -G), slice(G, -G))
        U1 = U0.copy(); U1[I] += F32(dt) * self.rhs(U0); self._floor(U1)
        U2 = U0.copy(); U2[I] = F32(0.75) * U0[I] + F32(0.25) * (U1[I] + F32(dt) * self.rhs(U1)); self._floor(U2)
        U0[I] = F32(1 / 3) * U0[I] + F32(2 / 3) * (U2[I] + F32(dt) * self.rhs(U2)); self._floor(U0)
        self.t += dt
        self.steps += 1
        return dt

    def run_until(self, t_end: float) -> None:
        while self.t < t_end - 1e-9:
            self.step(t_end - self.t)


# --------------------------------------------------------------------------- validation


def billig_cylinder(M: float) -> float:
    """Distance de détachement du choc devant un cylindre, Δ/R (Billig, 1967)."""
    return 0.386 * math.exp(4.67 / M ** 2)


def standoff_row(rho: np.ndarray, row: float, x_body: float, M: float) -> float:
    """Abscisse (mailles) du choc sur une ligne : densité à mi-chemin entre l'amont et l'aval
    d'un choc droit, interpolée linéairement ; renvoie la distance au corps x_body."""
    r2 = (GAMMA + 1) * M * M / ((GAMMA - 1) * M * M + 2)
    mid = 0.5 * (1 + r2)
    j0 = int(math.floor(row)); w = row - j0
    line = (1 - w) * rho[j0] + w * rho[j0 + 1] if w > 0 else rho[j0]
    k = int(np.argmax(line > mid))
    xs = k - 1 + (mid - line[k - 1]) / (line[k] - line[k - 1])
    return x_body - xs


def validate(M: float, r_cells: int, log=print) -> dict:
    """Cylindre de rayon r_cells, même Mach, jusqu'à l'état stationnaire du choc au nez."""
    R = r_cells
    nx, ny = int(2.6 * R), int(4.8 * R)
    cx, cy = 2.1 * R, ny / 2 - 0.5                  # centre ; la ligne d'arrêt tombe entre deux lignes
    sim = Euler2D(nx, ny, 1 / R, circle(R, (cx, cy)), M)
    x_body = cx - R
    t0, last, hist = time.perf_counter(), None, []
    chunk = 0.5 * R * float(sim.h) * 4 / M           # 2 rayons parcourus à la vitesse amont
    while True:
        sim.run_until(sim.t + chunk)
        rho = sim.interior_prim()[0]
        d = standoff_row(rho, cy, x_body, M)
        hist.append(d)
        if last is not None and abs(d - last) < 0.02 and len(hist) > 6:
            break
        if len(hist) > 60:
            break
        last = d
    W = sim.interior_prim()
    # pression d'arrêt : cellule fluide juste devant le nez, comparée à Rayleigh (tube de Pitot)
    p0 = float(W[3][int(cy):int(cy) + 2, int(x_body) - 1].mean())
    g = GAMMA
    pit = ((g + 1) ** 2 * M * M / (4 * g * M * M - 2 * (g - 1))) ** (g / (g - 1)) * (1 - g + 2 * g * M * M) / (g + 1)
    p0_th = pit / g
    ratio = float(d) / R
    ref = billig_cylinder(M)
    out = {"r_cells": R, "grid": [nx, ny], "steps": sim.steps, "seconds": round(time.perf_counter() - t0, 1),
           "standoff_over_r": round(ratio, 4), "billig_over_r": round(ref, 4),
           "gap_pct": round((ratio - ref) / ref * 100, 2),
           "p0_over_pinf": round(p0 / float(sim.winf[3]), 2), "rayleigh_p0_over_pinf": round(p0_th / float(sim.winf[3]), 2),
           "p0_gap_pct": round((p0 - p0_th) / p0_th * 100, 2)}
    log(f"  cylindre R = {R} mailles ({nx}×{ny}) : Δ/R = {ratio:.4f}, Billig {ref:.4f}, écart "
        f"{out['gap_pct']:+.2f} % ; p0/p∞ = {out['p0_over_pinf']} (Rayleigh {out['rayleigh_p0_over_pinf']}) ; "
        f"{sim.steps} pas, {out['seconds']} s")
    return out


# --------------------------------------------------------------------------- simulation

D_CELLS = 80                # diamètre de la capsule, en mailles (grille fine)
NX, NY = 640, 240           # 8 D × 3 D
NOSE = (1.5, 1.5)           # nez de la capsule (en D depuis le coin haut gauche)
T_COARSE = 25.0             # mise en régime sur la grille grossière (×1/2), en D/u∞
T_SETTLE = 2.0              # réajustement après passage sur la grille fine
T_MEASURE = 5.0             # mesure de la période du sillage
PERIODS = 2                 # périodes enregistrées si le sillage est périodique
SPAN_APERIODIC = 3.7        # sinon, durée enregistrée (D/u∞), raccordée par un fondu
FPS, SECONDS = 24, 7
FADE = 12                   # images de fondu (0,5 s) si le raccord n'est pas net
PROBE_XB = 2.3              # sonde du sillage : sur l'axe, à 2,3 D du nez


def capsule_cells(alpha: float, d_cells: int) -> np.ndarray:
    return place(capsule_outline(), alpha, (NOSE[0] * d_cells, NOSE[1] * d_cells), d_cells)


def body_point(alpha: float, xb: float, yb: float, d_cells: int) -> tuple[float, float]:
    p = place(np.array([[xb, yb]]), alpha, (NOSE[0] * d_cells, NOSE[1] * d_cells), d_cells)[0]
    return float(p[0]), float(p[1])


def refine(coarse: Euler2D, fine: Euler2D) -> None:
    """État grossier → grille fine (×2, constant par maille, conservatif) ; les mailles fluides
    fines dont la mère était solide prennent la moyenne de leurs voisines déjà remplies."""
    Wc = coarse.interior_prim()
    W = Wc.repeat(2, 1).repeat(2, 2)
    bad = fine.fluid_i & coarse.solid.repeat(2, 0).repeat(2, 1)
    ok = ~bad & fine.fluid_i
    while bad.any():
        acc = np.zeros_like(W); cnt = np.zeros(bad.shape, F32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            src = np.roll(ok, (dy, dx), (0, 1))
            acc += np.roll(W, (dy, dx), (1, 2)) * src
            cnt += src
        fill = bad & (cnt > 0)
        W[:, fill] = acc[:, fill] / cnt[fill]
        ok |= fill; bad &= ~fill
    fine.set_prim(W)
    fine.t = coarse.t


def period_of(t: np.ndarray, s: np.ndarray, lo: float, hi: float) -> tuple[float, float]:
    """Période d'un signal échantillonné irrégulièrement : autocorrélation (normalisée, non
    biaisée) sur une grille régulière, premier pic dépassant 70 % du plus haut, affiné par
    une parabole. Renvoie (période, hauteur du pic ∈ [−1, 1])."""
    tu = np.linspace(t[0], t[-1], 2048)
    x = np.interp(tu, t, s); x = x - x.mean()
    n, dt = len(x), tu[1] - tu[0]
    ac = np.correlate(x, x, "full")[n - 1:] / np.arange(n, 0, -1)
    ac /= ac[0]
    i0, i1 = int(lo / dt), min(int(hi / dt), n - 2)
    peaks = [i for i in range(i0 + 1, i1) if ac[i] >= ac[i - 1] and ac[i] >= ac[i + 1]]
    if not peaks:
        return float("nan"), 0.0
    top = max(ac[i] for i in peaks)
    i = next(i for i in peaks if ac[i] >= 0.7 * top)
    y0, y1, y2 = ac[i - 1:i + 2]
    return (i + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)) * dt, float(ac[i])


def body_frame(alpha: float) -> tuple[np.ndarray, np.ndarray]:
    """Pour chaque maille fine : distance au contour (en D) et abscisse le long de l'axe (en D)."""
    poly = capsule_cells(alpha, D_CELLS)
    yy, xx = np.mgrid[0:NY, 0:NX].astype(np.float64)
    x0, y0 = NOSE[0] * D_CELLS, NOSE[1] * D_CELLS
    a = math.radians(alpha)
    xb = ((xx - x0) * math.cos(a) - (yy - y0) * math.sin(a)) / D_CELLS
    dist = np.full((NY, NX), 9.0)
    box = (xx > x0 - 1.0 * D_CELLS) & (xx < x0 + 1.6 * D_CELLS)
    cx, cy, _, _ = closest_on_polygon(poly, xx[box], yy[box])
    dist[box] = np.hypot(xx[box] - cx, yy[box] - cy) / D_CELLS
    return dist.astype(F32), xb.astype(F32)


SCH_EPS = 0.8               # |∇ρ| de référence (ρ∞ par D) de l'échelle logarithmique


def schlieren(rho: np.ndarray) -> np.ndarray:
    gy, gx = np.gradient(rho)
    return np.log1p(np.hypot(gx, gy) * F32(D_CELLS / SCH_EPS))


def simulate(M: float, alpha: float, log=print) -> dict:
    t_all = time.perf_counter()
    u = M                                              # vitesse amont (c∞ = 1, D = 1)
    # 1. mise en régime sur la grille grossière
    dc = D_CELLS // 2
    coarse = Euler2D(NX // 2, NY // 2, 1 / dc, capsule_cells(alpha, dc), M)
    coarse.run_until(T_COARSE / u)
    log(f"  grossier {NX // 2}×{NY // 2} : {coarse.steps} pas, {time.perf_counter() - t_all:.0f} s, "
        f"pic {peak_mb():.0f} Mo")
    # 2. grille fine
    sim = Euler2D(NX, NY, 1 / D_CELLS, capsule_cells(alpha, D_CELLS), M)
    refine(coarse, sim)
    coarse_steps = coarse.steps
    del coarse
    sim.run_until(sim.t + T_SETTLE / u)
    px, py = body_point(alpha, PROBE_XB, 0.0, D_CELLS)
    pj, pi = int(round(py)), int(round(px))
    ts, vs = [], []
    t_end = sim.t + T_MEASURE / u
    while sim.t < t_end - 1e-9:
        sim.step(t_end - sim.t)
        U = sim.U[:, G + pj, G + pi]
        ts.append(sim.t * u); vs.append(float(U[2] / U[0]))
    period, peak = period_of(np.array(ts), np.array(vs), 0.6, 0.5 * T_MEASURE)
    periodic = peak >= 0.8 and period == period
    span = PERIODS * period if periodic else SPAN_APERIODIC
    log(f"  fin {NX}×{NY} : période du sillage {period:.3f} D/u (pic d'autocorrélation {peak:.2f}) -> "
        f"{'périodique' if periodic else 'pas de période nette'} ; boucle de {span:.2f} D/u ; "
        f"{time.perf_counter() - t_all:.0f} s")
    # 3. enregistrement : n images sur la boucle, plus FADE images au-delà (fondu éventuel)
    n = FPS * SECONDS
    dt_f = span / n / u
    t0 = sim.t
    dist, xb = body_frame(alpha)
    T0 = 1 + (GAMMA - 1) / 2 * M * M                   # température d'arrêt / T∞ (gaz parfait)
    near = np.clip((0.62 - dist) / 0.3, 0, 1) * np.clip((0.32 - xb) / 0.22, 0, 1)
    sch = np.empty((n + FADE, NY, NX), np.uint16)
    heat = np.empty((n + FADE, NY, NX), np.uint16)
    scale = None
    rho0 = rho_prev = None
    steps_frame = []
    seam = frame_step = 0.0
    for i in range(n + FADE):
        sim.run_until(t0 + i * dt_f)
        W = sim.interior_prim()
        rho = W[0].copy()
        rho[sim.solid] = 1.0
        s = schlieren(rho)
        s[sim.solid] = 0
        if scale is None:
            scale = float(np.percentile(s[sim.fluid_i], 99.7))
        sch[i] = (np.clip(s / scale, 0, 1) * 65535).astype(np.uint16)
        T = GAMMA * W[3] / W[0]
        hm = np.clip((T / T0 - 0.55) / 0.43, 0, 1) * near
        hm[sim.solid] = 0
        heat[i] = (hm * 65535).astype(np.uint16)
        if i == 0:
            rho0 = rho
        if rho_prev is not None and i < n:
            steps_frame.append(float(np.abs(rho - rho_prev)[sim.fluid_i].mean()))
        if i == n:
            seam = float(np.abs(rho - rho0)[sim.fluid_i].mean())
        rho_prev = rho
    frame_step = float(np.mean(steps_frame))
    seam_ratio = seam / frame_step
    fade = (not periodic) or seam_ratio > 3.0
    # 4. détachement du choc sur la capsule : le long de la ligne amont passant par le nez
    rho = sim.interior_prim()[0]
    nose_y = NOSE[1] * D_CELLS
    d_caps = standoff_row(rho, nose_y, NOSE[0] * D_CELLS, M) / D_CELLS
    secs = time.perf_counter() - t_all
    log(f"  enregistré : raccord {seam_ratio:.2f} × l'écart entre images voisines -> "
        f"{'fondu de ' + str(FADE) + ' images' if fade else 'boucle sans fondu'} ; "
        f"choc à {d_caps:.3f} D du nez ; {sim.steps + coarse_steps} pas en {secs:.0f} s, floors {sim.floors}")
    return {"sch": sch, "heat": heat, "solid": sim.solid, "poly": sim.poly, "period": period, "peak": peak,
            "periodic": periodic, "span": span, "fade": fade, "seam_ratio": seam_ratio,
            "standoff_d": float(d_caps), "steps_fine": sim.steps, "steps_coarse": coarse_steps, "seconds": secs}


# --------------------------------------------------------------------------- rendu

SCALE = 2.5                 # pixels par maille
BAND = 96                   # bande de légende (deux lignes)
SIM_W, SIM_H = int(NX * SCALE), int(NY * SCALE)
OUT_W, OUT_H = SIM_W, SIM_H + BAND

# Strioscopie : du fond vers l'or ; température : orange incandescent.
RAMPS = {
    "dark": {"sch": ["#0A0F1E", "#4A3A1E", "#C99A45", "#F6E3B4"], "heat": ["#E2551B", "#F59A4A"], "heat_a": 0.92},
    "light": {"sch": ["#FBF6EF", "#E6D3A8", "#A8792A", "#5C3E0C"], "heat": ["#F59A4A", "#E2551B"], "heat_a": 0.88},
}


def lut(stops: list[str], xs=(0, 0.35, 0.7, 1.0), n: int = 1024) -> np.ndarray:
    t = np.linspace(0, 1, n)
    cols = np.stack([hex_rgb(s) for s in stops])
    return np.stack([np.interp(t, xs[:len(stops)], cols[:, c]) for c in range(3)], 1).astype(F32)


def overlay(mode: str, alpha: float, M: float, day: date, gap_pct: float):
    """Capsule dessinée comme un plan coté, cartouche et légende : dessinés à ×2 puis réduits."""
    from PIL import Image, ImageDraw, ImageFont

    pal = PALETTE[mode]
    S = 2
    Wd, Hd = OUT_W * S, OUT_H * S
    im = Image.new("RGBA", (Wd, Hd), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = SCALE * S

    def P(x, y):                                     # maille → pixel de dessin
        return ((x + 0.5) * k, (y + 0.5) * k)

    def B(xb, yb):                                   # coordonnées corps (D) → pixel de dessin
        return P(*body_point(alpha, xb, yb, D_CELLS))

    def rgba(h, a=255):
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) + (a,)

    mono = lambda px: ImageFont.truetype(str(FONTS / "IBMPlexMono-Regular.ttf"), px * S)
    ink, muted, line, bg = pal["ink"], pal["muted"], pal["line"], pal["bg"]
    thin = S + 1

    def dashed(p, q, on=7, off=7, width=1, col=muted, a_=255, dot=False):
        p, q = np.array(p, float), np.array(q, float)
        L = np.linalg.norm(q - p); u = (q - p) / L
        s = 0.0
        while s < L:
            e = min(s + on * S, L)
            d.line([tuple(p + u * s), tuple(p + u * e)], fill=rgba(col, a_), width=width * S)
            if dot and e + 2.5 * S < L:                       # trait mixte : un point entre deux traits
                c = p + u * (e + off * S / 2)
                d.line([tuple(c - u * S), tuple(c + u * S)], fill=rgba(col, a_), width=width * S)
            s = e + off * S

    # capsule : plein (fond) et contour net
    outline = capsule_outline(120, 24)
    pts = [P(*q) for q in place(outline, alpha, (NOSE[0] * D_CELLS, NOSE[1] * D_CELLS), D_CELLS)]
    d.polygon(pts, fill=rgba(bg))
    d.line(pts + [pts[0]], fill=rgba(ink), width=int(2.2 * S), joint="curve")
    back = float(outline[:, 0].max())

    # axe (trait mixte), référence horizontale et arc d'incidence, à l'intérieur de la capsule
    dashed(B(-0.16, 0), B(back + 0.22, 0), 12, 7, 1, ink, 170, dot=True)
    nose = np.array(B(0, 0))
    dashed(tuple(nose), tuple(nose + np.array([0.5 * D_CELLS * k, 0])), 4, 5, 1, muted)
    r = 0.42 * D_CELLS * k
    d.arc([nose[0] - r, nose[1] - r, nose[0] + r, nose[1] + r], -alpha, 0, fill=rgba(muted), width=thin)
    am = math.radians(alpha / 2)
    d.text((nose[0] + (r + 8 * S) * math.cos(am), nose[1] - (r + 8 * S) * math.sin(am)), "i",
           font=mono(24), fill=rgba(muted), anchor="lm")

    # cote du diamètre, en arrière du culot : lignes de rappel parallèles à l'axe
    xs = float(outline[np.argmax(outline[:, 1]), 0])           # abscisse de l'épaulement
    xd = back + 0.42
    for sgn in (1, -1):
        d.line([B(xs + 0.06, sgn * 0.5), B(xd + 0.07, sgn * 0.5)], fill=rgba(muted), width=thin)
    A_, B_ = np.array(B(xd, 0.5)), np.array(B(xd, -0.5))
    d.line([tuple(A_), tuple(B_)], fill=rgba(muted), width=thin)
    u = (B_ - A_) / np.linalg.norm(B_ - A_); nrm = np.array([-u[1], u[0]])
    for tip, sgn in ((A_, 1), (B_, -1)):                      # pointes ouvertes
        for side in (-1, 1):
            q = tip + u * sgn * 11 * S + nrm * side * 5.5 * S
            d.line([tuple(tip), tuple(q)], fill=rgba(muted), width=thin)
    txt = f"D = {D_CELLS}"
    f30 = mono(28)
    tw = int(d.textlength(txt, font=f30)) + 16 * S
    lab = Image.new("RGBA", (tw, 44 * S), rgba(bg, 0))
    ld = ImageDraw.Draw(lab)
    ld.rectangle([0, 8 * S, tw, 36 * S], fill=rgba(bg, 235))
    ld.text((tw / 2, 22 * S), txt, font=f30, fill=rgba(muted), anchor="mm")
    rot = lab.rotate(90 + alpha, resample=Image.BICUBIC, expand=True)
    mid = (A_ + B_) / 2
    im.alpha_composite(rot, (int(mid[0] - rot.width / 2), int(mid[1] - rot.height / 2)))

    # bande de légende : horizon puis deux lignes de texte
    y0 = SIM_H * S
    d.rectangle([0, y0, Wd, Hd], fill=rgba(bg))
    d.line([(0, y0), (Wd, y0)], fill=rgba(ink if mode == "light" else pal["sun"]), width=int(1.5 * S))
    f_leg = mono(26)
    fr = lambda x, n=1: f"{x:.{n}f}".replace(".", ",")
    l1 = (f"Capsule type Apollo, section 2D · Mach {fr(M)} · incidence {fr(alpha)}° · "
          f"calcul du {day:%d.%m.%Y}")
    sign = "+" if gap_pct >= 0 else "−"
    l2 = (f"Euler 2D, gaz parfait · HLLC/MUSCL · {NX} × {NY} mailles · choc détaché à "
          f"{sign}{fr(abs(gap_pct))} % de Billig")
    ya, yb = y0 + 30 * S, y0 + 66 * S
    for txt_, y_ in ((l1, ya), (l2, yb)):
        if d.textlength(txt_, font=f_leg) > Wd - 80 * S:
            raise ValueError("légende trop longue pour la bande")
        d.text((40 * S, y_), txt_, font=f_leg, fill=rgba(muted), anchor="lm")

    # cartouche, et clé des couleurs en haut à droite
    f_c = mono(25)
    d.text((40 * S, 34 * S), f"WILSUNRISE / {sheet_no('reentry')}", font=f_c, fill=rgba(pal["sun_text"]), anchor="lm")
    xk = Wd - 40 * S
    ramp = RAMPS[mode]
    keys = (("TEMPÉRATURE", ramp["heat"][1]), ("STRIOSCOPIE (GRADIENT DE DENSITÉ)", ramp["sch"][2]))
    kw = sum(d.textlength(lb, font=f_c) + 12 * S + 16 * S for lb, _ in keys) + 30 * S
    # fond sous la clé : le choc de recompression du sillage sort souvent par ce coin
    d.rounded_rectangle([xk - kw - 12 * S, 14 * S, xk + 12 * S, 54 * S], radius=6 * S, fill=rgba(bg, 225))
    for label, col in (("TEMPÉRATURE", ramp["heat"][1]), ("STRIOSCOPIE (GRADIENT DE DENSITÉ)", ramp["sch"][2])):
        tl = d.textlength(label, font=f_c)
        d.text((xk, 34 * S), label, font=f_c, fill=rgba(muted), anchor="rm")
        xk -= tl + 12 * S
        d.rectangle([xk - 16 * S, 34 * S - 8 * S, xk, 34 * S + 8 * S], fill=rgba(col))
        xk -= 16 * S + 30 * S

    rad = 11 * S
    d.rounded_rectangle([S, S, Wd - S - 1, Hd - S - 1], radius=rad, outline=rgba(line), width=2 * S)
    small = im.resize((OUT_W, OUT_H), Image.LANCZOS)
    mask = Image.new("L", (Wd, Hd), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, Wd - 1, Hd - 1], radius=rad, fill=255)
    return small, mask.resize((OUT_W, OUT_H), Image.LANCZOS)


def _up(a: np.ndarray) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.fromarray(a.astype(F32), "F").resize((SIM_W, SIM_H), Image.BICUBIC), F32)


def render(res: dict, alpha: float, M: float, day: date, gap_pct: float, out_dir: Path, quality: int,
           count: int | None = None) -> dict:
    """Images une par une : cartes stockées (uint16, taille de la grille) → couleurs → deux
    encodeurs WebP. Avec fondu, la boucle affichée commence à l'image FADE et ses FADE dernières
    images glissent vers les premières enregistrées : la dernière rejoint la première."""
    from PIL import Image

    n = FPS * SECONDS if count is None else count
    F = FADE if res["fade"] else 0
    ctx = {}
    for mode in ("light", "dark"):
        ov, corner = overlay(mode, alpha, M, day, gap_pct)
        ov = np.asarray(ov, F32)
        r = RAMPS[mode]
        ctx[mode] = {"sch": lut(r["sch"]), "h0": hex_rgb(r["heat"][0]), "h1": hex_rgb(r["heat"][1]),
                     "ha": F32(r["heat_a"]), "ov_rgb": ov[..., :3].copy(), "ov_a": ov[..., 3:4] / 255,
                     "alpha": np.asarray(corner, np.uint8), "bg": hex_rgb(PALETTE[mode]["bg"]),
                     "canvas": np.empty((OUT_H, OUT_W, 3), F32), "rgba": np.empty((OUT_H, OUT_W, 4), np.uint8),
                     "enc": WebPStream((OUT_W, OUT_H), quality)}
    ms = durations(n, FPS)
    total = FPS * SECONDS
    for j in range(n):
        i = j + F                                   # image enregistrée affichée
        s = res["sch"][i].astype(F32) / 65535
        h = res["heat"][i].astype(F32) / 65535
        if F and i >= total:                        # fondu vers l'image enregistrée i − total
            w = (i - total + 1) / (F + 1)
            s = (1 - w) * s + w * res["sch"][i - total].astype(F32) / 65535
            h = (1 - w) * h + w * res["heat"][i - total].astype(F32) / 65535
        s = np.clip(_up(s), 0, 1) ** 0.9
        h = np.clip(_up(h), 0, 1)[..., None]
        idx = (s * 1023).astype(np.int32)
        for mode, c in ctx.items():
            rgb = c["sch"][idx]
            hc = c["h0"] + (c["h1"] - c["h0"]) * h
            a = c["ha"] * h ** 0.8
            rgb = rgb * (1 - a) + hc * a
            cv = c["canvas"]
            cv[:SIM_H] = rgb
            cv[SIM_H:] = c["bg"]
            cv *= 1 - c["ov_a"]
            cv += c["ov_rgb"] * c["ov_a"]
            np.clip(cv, 0, 255, out=cv)
            c["rgba"][..., :3] = cv
            c["rgba"][..., 3] = c["alpha"]
            c["enc"].add(Image.fromarray(c["rgba"], "RGBA"), ms[j])
        if j % 24 == 0:
            print(f"  image {j + 1}/{n}  pic mémoire {peak_mb():.0f} Mo", flush=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for mode, c in ctx.items():
        path = out_dir / f"reentry-{mode}.webp"
        sizes[mode] = c["enc"].close(path)
        print(f"{path}  {sizes[mode] / 1e6:.2f} Mo")
    return sizes


# --------------------------------------------------------------------------- programme


def main() -> None:
    global NX, NY, D_CELLS, T_COARSE, T_SETTLE, T_MEASURE, SIM_W, SIM_H, OUT_W, OUT_H, SCALE
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    ap.add_argument("--bench", type=int, default=0, help="mesure : N pas sur la grille fine puis arrêt")
    ap.add_argument("--trial", action="store_true", help="essai réduit (grille ÷ 2, temps courts, 24 images)")
    ap.add_argument("--quality", type=int, default=50)
    ap.add_argument("--out", type=Path, default=ASSETS)
    args = ap.parse_args()
    np.seterr(all="ignore")          # branches non retenues de np.where (états de mailles solides)

    M, alpha = mach(args.date), incidence(args.date)
    t_start = time.perf_counter()
    if args.bench:
        sim = Euler2D(NX, NY, 1 / D_CELLS, capsule_cells(alpha, D_CELLS), M)
        t0 = time.perf_counter()
        for _ in range(args.bench):
            sim.step()
        dt = time.perf_counter() - t0
        print(f"{args.bench} pas en {dt:.1f} s ({dt / args.bench * 1000:.0f} ms/pas), pic {peak_mb():.0f} Mo")
        return
    count = None
    if args.trial:
        NX, NY, D_CELLS, T_COARSE, T_SETTLE, T_MEASURE = NX // 2, NY // 2, D_CELLS // 2, 8.0, 1.0, 4.0
        SCALE = 5.0
        count = 24
    print(f"capsule type Apollo  Mach {M:.2f}  i = {alpha:.2f}°  grille {NX}×{NY}  D = {D_CELLS} mailles")

    print("validation : cylindre, même Mach")
    val = [validate(M, r) for r in ((10, 20) if args.trial else (20, 40))]
    gap = val[-1]["gap_pct"]

    res = simulate(M, alpha)
    print(f"[mém] après simulation : pic {peak_mb():.0f} Mo")
    t0 = time.perf_counter()
    q = args.quality
    for q in [q] + [x for x in (40, 30) if x < q]:
        sizes = render(res, alpha, M, args.date, gap, args.out, q, count)
        if max(sizes.values()) <= 4.9e6:
            break
        print(f"WebP au-dessus de 4,9 Mo à la qualité {q} : nouveau rendu plus compressé")
    t_render = time.perf_counter() - t0
    print(f"[mém] après rendu : pic {peak_mb():.0f} Mo ; rendu {t_render:.0f} s ; total "
          f"{time.perf_counter() - t_start:.0f} s")
    if args.trial or args.out != ASSETS:
        return

    fr = lambda x, n=1: f"{x:.{n}f}".replace(".", ",")
    meta = {
        "date": args.date.isoformat(), "body": "capsule type Apollo, section plane 2D",
        "geometry_d": {"nose_radius": RN, "shoulder_radius": RS, "aft_cone_half_angle_deg": CONE, "base_radius": RB},
        "mach": round(M, 2), "alpha_deg": round(alpha, 2), "gamma": GAMMA,
        "method": "Euler 2D, volumes finis, HLLC (HLL près des chocs forts), MUSCL van Leer, SSP-RK3, cellules fantômes",
        "grid": [NX, NY], "d_cells": D_CELLS, "coarse_grid": [NX // 2, NY // 2],
        "steps_coarse": res["steps_coarse"], "steps_fine": res["steps_fine"],
        "wake_period_d_over_u": round(res["period"], 3), "wake_autocorr_peak": round(res["peak"], 3),
        "periodic": bool(res["periodic"]), "loop_d_over_u": round(res["span"], 3),
        "seam_over_frame_step": round(res["seam_ratio"], 2), "fade_frames": FADE if res["fade"] else 0,
        "standoff_capsule_over_d": round(res["standoff_d"], 4),
        "validation_cylinder": val, "sim_seconds": round(res["seconds"], 1), "render_seconds": round(t_render, 1),
        "peak_rss_mb": round(peak_mb()), "webp_quality": q,
        "webp_light_bytes": sizes["light"], "webp_dark_bytes": sizes["dark"], "frames": FPS * SECONDS, "fps": FPS,
    }
    meta["alt"] = (f"Simulation numérique d'une capsule de forme type Apollo (section 2D) en rentrée "
                   f"atmosphérique, Mach {fr(M)}, incidence {fr(alpha)}°, équations d'Euler en gaz parfait : "
                   f"choc détaché courbe devant le bouclier et sillage instationnaire, en strioscopie "
                   f"numérique dorée ; gaz de choc chaud près du bouclier en orange. Calcul du "
                   f"{args.date:%d.%m.%Y}.")
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "reentry.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
