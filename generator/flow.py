"""Écoulement autour d'un profil NACA en forte incidence : Boltzmann sur réseau D2Q9.

Simulation réelle, recalculée chaque nuit (GitHub Actions) :
- réseau D2Q9, collision BGK régularisée (projection des moments hors équilibre sur
  l'ordre 2), stable à τ proche de 0,5 ;
- entrée Zou-He à vitesse imposée, sortie libre (gradient nul), frontières haute et
  basse à l'équilibre de l'écoulement amont, profil en rebond (bounce-back) ;
- incidence tirée de la date : l'image change vraiment chaque jour ;
- après la mise en régime, la période de lâcher est mesurée sur une sonde du sillage,
  puis un nombre entier de périodes est enregistré : la boucle raccorde sans fondu.

Rendu : vorticité (bleu horaire, orange anti-horaire), traceurs advectés par le champ
enregistré (trajectoires périodiques, donc raccord aussi), profil dessiné comme un plan
coté, légende IBM Plex Mono. Sorties : assets/flow-{light,dark}.webp, data/flow.json.

Usage : python generator/flow.py [--date AAAA-MM-JJ] [--bench]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import resource
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, FONTS, PALETTE, ROOT, sheet_no  # noqa: E402

TZ = ZoneInfo("Europe/Paris")

# --------------------------------------------------------------------------- réseau D2Q9

CX = np.array([0, 1, 0, -1, 0, 1, -1, -1, 1])
CY = np.array([0, 0, 1, 0, -1, 1, 1, -1, -1])
W = np.array([4 / 9] + [1 / 9] * 4 + [1 / 36] * 4, dtype=np.float32)
OPP = np.array([0, 3, 4, 1, 2, 7, 8, 5, 6])

# Paramètres de la simulation (unités du réseau).
NX, NY = 800, 300          # mailles
CHORD = 110                # corde du profil, en mailles
U0 = 0.08                  # vitesse amont (Mach réseau ≈ 0,14)
RE = 600                   # Reynolds sur la corde
PROFILE = "0012"           # NACA 4 chiffres
LE_X, LE_Y = 150, 128      # bord d'attaque (colonne, ligne ; y vers le bas)


def incidence(day: date) -> float:
    """Incidence du jour, entre 15,0° et 21,0°, déterministe (empreinte de la date)."""
    h = int(hashlib.sha256(day.isoformat().encode()).hexdigest(), 16)
    return 15.0 + (h % 601) / 100


def naca_outline(code: str, n: int = 160) -> np.ndarray:
    """Contour d'un NACA 4 chiffres (bord de fuite fermé), corde unité, sens trigo."""
    m, p, t = int(code[0]) / 100, int(code[1]) / 10, int(code[2:]) / 100
    beta = np.linspace(0, math.pi, n)
    x = (1 - np.cos(beta)) / 2
    yt = 5 * t * (0.2969 * np.sqrt(x) - 0.1260 * x - 0.3516 * x**2 + 0.2843 * x**3 - 0.1036 * x**4)
    if m > 0:
        yc = np.where(x < p, m / p**2 * (2 * p * x - x**2), m / (1 - p) ** 2 * (1 - 2 * p + 2 * p * x - x**2))
        dyc = np.where(x < p, 2 * m / p**2 * (p - x), 2 * m / (1 - p) ** 2 * (p - x))
    else:
        yc, dyc = np.zeros_like(x), np.zeros_like(x)
    th = np.arctan(dyc)
    xu, yu = x - yt * np.sin(th), yc + yt * np.cos(th)
    xl, yl = x + yt * np.sin(th), yc - yt * np.cos(th)
    return np.concatenate([np.stack([xu[::-1], yu[::-1]], 1), np.stack([xl[1:], yl[1:]], 1)])


def to_grid(pts: np.ndarray, alpha: float) -> np.ndarray:
    """Corde unité → mailles, nez relevé de `alpha` (y vers le bas)."""
    a = math.radians(alpha)
    x, y = pts[:, 0] * CHORD, -pts[:, 1] * CHORD          # extrados vers le haut de l'image
    return np.stack([LE_X + x * math.cos(a) - y * math.sin(a), LE_Y + x * math.sin(a) + y * math.cos(a)], 1)


def polygon_mask(poly: np.ndarray, nx: int, ny: int) -> np.ndarray:
    """Cellules dont le centre est dans le polygone (règle pair-impair, vectorisée)."""
    yy, xx = np.mgrid[0:ny, 0:nx].astype(np.float32)
    inside = np.zeros((ny, nx), bool)
    x0, y0 = poly[:, 0], poly[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    for a, b, c, d in zip(x0, y0, x1, y1):
        if b == d:
            continue
        cond = (yy >= min(b, d)) & (yy < max(b, d))
        xi = a + (yy - b) * (c - a) / (d - b)
        inside ^= cond & (xx < xi)
    return inside


# --------------------------------------------------------------------------- solveur

class LBM:
    def __init__(self, solid: np.ndarray, u0: float, nu: float):
        self.solid = solid
        self.u0 = u0
        self.tau = 3 * nu + 0.5
        k = np.float32(1 - 1 / self.tau)
        cx, cy = CX.astype(np.float32), CY.astype(np.float32)
        # coefficients de reconstruction régularisée : w_i/(2 cs⁴) · Q_i, déjà × (1 − 1/τ)
        self.qxx = (k * W * 4.5 * (cx * cx - 1 / 3)).astype(np.float32)
        self.qyy = (k * W * 4.5 * (cy * cy - 1 / 3)).astype(np.float32)
        self.qxy = (k * W * 9.0 * cx * cy).astype(np.float32)
        self.cxx, self.cyy, self.cxy = cx * cx, cy * cy, cx * cy
        shape = (NY, NX)
        self.f = np.empty((9,) + shape, np.float32)
        self.post = np.empty_like(self.f)
        self.feq(np.ones(shape, np.float32), np.zeros(shape, np.float32), np.zeros(shape, np.float32), self.f)
        self.sy, self.sx = np.nonzero(solid)
        self.step_no = 0
        # tranches de propagation (sans repli : les bords sont réécrits par les conditions aux limites)
        self.slices = []
        for i in range(9):
            sy, sx = int(CY[i]), int(CX[i])
            dst = (slice(max(sy, 0), NY + min(sy, 0)), slice(max(sx, 0), NX + min(sx, 0)))
            src = (slice(max(-sy, 0), NY + min(-sy, 0)), slice(max(-sx, 0), NX + min(-sx, 0)))
            self.slices.append((dst, src))

    @staticmethod
    def feq(rho, ux, uy, out):
        # scalaires Python : un entier numpy ferait tout repasser en float64
        usq = 1.5 * (ux * ux + uy * uy)
        base = 1 - usq
        for i in range(9):
            w, cx, cy = float(W[i]), int(CX[i]), int(CY[i])
            if i == 0:
                np.multiply(rho, base, out=out[0]); out[0] *= w
                continue
            cu = ux if (cx, cy) == (1, 0) else -ux if (cx, cy) == (-1, 0) else uy if (cx, cy) == (0, 1) \
                else -uy if (cx, cy) == (0, -1) else cx * ux + cy * uy
            cu = 3 * cu
            out[i] = (w * rho) * (base + cu + 0.5 * cu * cu)
        return out

    def macro(self):
        f = self.f
        rho = f.sum(0)
        ux = (f[1] + f[5] + f[8] - f[3] - f[6] - f[7]) / rho
        uy = (f[2] + f[5] + f[6] - f[4] - f[7] - f[8]) / rho
        return rho, ux, uy

    def step(self):
        f, post = self.f, self.post
        # rampe de démarrage : évite le choc acoustique du départ impulsif
        u_in = self.u0 * min(1.0, self.step_no / 1500)

        rho, ux, uy = self.macro()
        self.feq(rho, ux, uy, post)
        neq = f - post
        pxx = np.tensordot(self.cxx, neq, 1)
        pyy = np.tensordot(self.cyy, neq, 1)
        pxy = np.tensordot(self.cxy, neq, 1)
        for i in range(9):                                  # BGK régularisée
            post[i] += self.qxx[i] * pxx + self.qyy[i] * pyy + self.qxy[i] * pxy
        post[:, self.sy, self.sx] = f[:, self.sy, self.sx]  # pas de collision dans le solide

        for i, (dst, src) in enumerate(self.slices):        # propagation
            f[i][dst] = post[i][src]

        f[:, self.sy, self.sx] = f[OPP[:, None], self.sy, self.sx]   # rebond sur le profil

        # entrée Zou-He (colonne 0), vitesse (u_in, 0)
        c = f[:, :, 0]
        r = (c[0] + c[2] + c[4] + 2 * (c[3] + c[6] + c[7])) / (1 - u_in)
        c[1] = c[3] + 2 / 3 * r * u_in
        c[5] = c[7] - 0.5 * (c[2] - c[4]) + r * u_in / 6
        c[8] = c[6] + 0.5 * (c[2] - c[4]) + r * u_in / 6
        # sortie libre (gradient nul) sur les populations entrantes
        for i in (3, 6, 7):
            f[i, :, -1] = f[i, :, -2]
        # haut et bas : équilibre de l'écoulement amont
        one = np.ones((2, NX), np.float32)
        edge = self.feq(one, one * u_in, one * 0, np.empty((9, 2, NX), np.float32))
        f[:, 0, :], f[:, -1, :] = edge[:, 0], edge[:, 1]
        self.step_no += 1


# --------------------------------------------------------------------------- simulation

SPIN = 22000               # pas de mise en régime : en dessous, le sillage évolue encore et deux
                           # états séparés de deux périodes diffèrent nettement (mesuré : raccord
                           # 3,5 % de U en partant à 12 000 pas, 0,5 % au-delà de 22 000)
MEASURE = 8000             # pas de mesure : période et choix de la boucle (≥ 3 lâchers)
PERIODS = 2                # périodes enregistrées
FPS, SECONDS = 24, 7
PROBE = (LE_X + int(2.2 * CHORD), LE_Y + int(0.35 * CHORD))   # sonde du sillage (x, y)


def probe_uy(sim: LBM) -> float:
    f = sim.f[:, PROBE[1], PROBE[0]]
    return float((f[2] + f[5] + f[6] - f[4] - f[7] - f[8]) / f.sum())


def shedding_period(signal: np.ndarray) -> float:
    """Période (en pas) par autocorrélation, pic raffiné par une parabole."""
    s = signal - signal.mean()
    n = len(s)
    ac = np.correlate(s, s, "full")[n - 1:] / np.arange(n, 0, -1)      # non biaisée
    lo, hi = 600, min(4000, n // 2)
    lag = lo + int(np.argmax(ac[lo:hi]))
    y0, y1, y2 = ac[lag - 1:lag + 2]
    return lag + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2)


def best_loop(snaps: np.ndarray, period: float, every: int) -> tuple[int, int, float]:
    """Paire (départ, fin) d'instantanés dont les champs se ressemblent le plus : départ dans
    la première période, fin à PERIODS périodes plus loin, ± 150 pas. Indices d'instantanés."""
    m = len(snaps)
    span0 = round(PERIODS * period / every)
    tol = 150 // every
    best = (0, span0, np.inf)
    for s in range(0, min(round(period / every), m - span0 - tol)):
        for e in range(s + span0 - tol, min(s + span0 + tol + 1, m)):
            d = float(np.abs(snaps[e] - snaps[s]).mean())
            if d < best[2]:
                best = (s, e, d)
    return best


def simulate(alpha: float) -> dict:
    poly = to_grid(naca_outline(PROFILE), alpha)
    solid = polygon_mask(poly, NX, NY)
    sim = LBM(solid, U0, U0 * CHORD / RE)
    t0 = time.perf_counter()
    for _ in range(SPIN):
        sim.step()

    # Mesure : sonde à chaque pas (période) et champ réduit tous les EVERY pas (choix de la boucle).
    # Le lâcher varie un peu d'un cycle à l'autre : on cherche la meilleure paire (départ, fin).
    f0, step0 = sim.f.copy(), sim.step_no
    EVERY = 10
    sig = np.empty(MEASURE)
    snaps = np.empty((MEASURE // EVERY, 2, NY // 4, NX // 4), np.float32)
    for k in range(MEASURE):
        if k % EVERY == 0:
            _, ux, uy = sim.macro()
            snaps[k // EVERY] = np.stack([ux[::4, ::4], uy[::4, ::4]])
        sim.step()
        sig[k] = probe_uy(sim)
    period = shedding_period(sig)
    s_idx, e_idx, _ = best_loop(snaps, period, EVERY)
    start, span = s_idx * EVERY, (e_idx - s_idx) * EVERY
    del snaps

    # Retour à l'état sauvegardé : le calcul est déterministe, il repasse par le même départ.
    sim.f[:] = f0
    sim.step_no = step0
    del f0
    for _ in range(start):
        sim.step()

    n = FPS * SECONDS
    targets = [round(i * span / n) for i in range(n + 1)]   # la dernière = la première, une boucle plus loin
    frames = np.empty((n, 2, NY, NX), np.float16)
    seam = None
    for k in range(targets[-1] + 1):
        if k in targets:
            i = targets.index(k)
            _, ux, uy = sim.macro()
            uv = np.stack([ux, uy]).astype(np.float16)
            uv[:, solid] = 0
            if i < n:
                frames[i] = uv
            else:
                seam = uv
        sim.step()
    secs = time.perf_counter() - t0
    # écart de raccord (état d'une boucle plus loin contre la première image), et pas moyen entre
    # deux images voisines pour comparaison
    f32 = lambda a: a.astype(np.float32)
    d = np.abs(f32(seam) - f32(frames[0])).mean() / U0
    step = np.mean([np.abs(f32(frames[i + 1]) - f32(frames[i])).mean() for i in range(0, n - 1, 8)]) / U0
    return {"poly": poly, "solid": solid, "frames": frames, "period": period, "span": span,
            # pas réellement calculés : mise en régime + mesure + second passage (départ + boucle)
            "start": start, "steps": SPIN + MEASURE + start + span + 1, "tau": sim.tau, "seconds": secs, "seam": float(d),
            "frame_step": float(step)}


# --------------------------------------------------------------------------- rendu

SCALE = 2                  # pixels par maille
BAND = 70                  # bande de légende sous la simulation (px)
OUT_W, OUT_H = NX * SCALE, NY * SCALE + BAND


def hex_rgb(h: str) -> np.ndarray:
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


# Rampes de vorticité : du fond vers la couleur saturée, puis plus claire (nuit) ou plus sombre (jour).
RAMPS = {
    "dark": {"neg": ["#0A0F1E", "#2D5FA8", "#86A8E7", "#D9E4FA"], "pos": ["#0A0F1E", "#E2551B", "#F59A4A", "#FCD9B4"],
             "tracer": "#E8ECF2", "tracer_a": 0.6},
    "light": {"neg": ["#FBF6EF", "#86A8E7", "#2D5FA8", "#1B3A6E"], "pos": ["#FBF6EF", "#F59A4A", "#E2551B", "#9E3209"],
              "tracer": "#1C1F26", "tracer_a": 0.45},
}


def lut(stops: list[str], n: int = 256) -> np.ndarray:
    xs = np.array([0, 0.45, 0.8, 1.0])
    t = np.linspace(0, 1, n)
    cols = np.stack([hex_rgb(s) for s in stops])
    return np.stack([np.interp(t, xs, cols[:, c]) for c in range(3)], 1).astype(np.float32)


# Les lignes du haut et du bas sont imposées à l'équilibre amont : la couche de cisaillement
# qu'elles créent est un artefact de frontière, pas de l'écoulement étudié. Atténuée à l'affichage.
_EDGE = np.clip(np.minimum(np.arange(NY), NY - 1 - np.arange(NY)) / 14.0, 0, 1).astype(np.float32)[:, None]


def vorticity(uv: np.ndarray) -> np.ndarray:
    """ω dans le sens trigonométrique à l'écran (l'axe des lignes pointe vers le bas)."""
    ux, uy = uv[0].astype(np.float32), uv[1].astype(np.float32)
    return -(np.gradient(uy, axis=1) - np.gradient(ux, axis=0)) * _EDGE


def advect(frames: np.ndarray, solid: np.ndarray, steps_per_frame: float, n_part: int = 8000,
           life: int = 72, seed: int = 7):
    n = len(frames)
    rng = np.random.default_rng(seed)
    birth = rng.integers(0, n, n_part)
    reach = U0 * steps_per_frame * life                 # distance parcourue en amont, hors domaine
    pos = np.stack([rng.uniform(-reach, NX - 1, n_part), rng.uniform(1, NY - 2, n_part)], 1).astype(np.float32)
    traj = np.empty((life, n_part, 2), np.float32)
    alive = np.ones(n_part, bool)
    flat = frames.reshape(n, 2, -1)                     # float16, lu par éléments

    def vel(p, fi):
        x, y = p[:, 0], p[:, 1]
        inside = x >= 0
        xc = np.clip(x, 0, NX - 1.001)
        yc = np.clip(y, 0, NY - 1.001)
        x0, y0 = xc.astype(np.int32), yc.astype(np.int32)
        fx, fy = xc - x0, yc - y0
        out = np.empty_like(p)
        i00 = y0 * NX + x0
        for c in range(2):
            # lecture élément par élément : (image de la particule, composante, maille)
            v = (flat[fi, c, i00] * (1 - fx) * (1 - fy) + flat[fi, c, i00 + 1] * fx * (1 - fy)
                 + flat[fi, c, i00 + NX] * (1 - fx) * fy + flat[fi, c, i00 + NX + 1] * fx * fy)
            out[:, c] = v
        out[~inside, 0], out[~inside, 1] = U0, 0
        return out

    for k in range(life):
        traj[k] = pos
        fi = (birth + k) % n
        # deux demi-pas RK2 par image
        for _ in range(2):
            h = steps_per_frame / 2
            v1 = vel(pos, fi)
            v2 = vel(pos + v1 * h / 2, fi)
            pos = pos + v2 * h
        ix = np.clip(pos[:, 0].astype(np.int32), 0, NX - 1)
        iy = np.clip(pos[:, 1].astype(np.int32), 0, NY - 1)
        alive &= ~(solid[iy, ix] & (pos[:, 0] >= 0)) & (pos[:, 1] > 0) & (pos[:, 1] < NY - 1) & (pos[:, 0] < NX)
        traj[k][~alive] = np.nan
    return birth, traj


def tracer_layer(birth, traj, i: int, n: int, acc: np.ndarray) -> np.ndarray:
    """Densité de traînées de l'image i, accumulée dans `acc` (tampon fixe, réutilisé)."""
    life = traj.shape[0]
    age = (i - birth) % n
    TRAIL = 4                                            # traînée sur les 4 dernières images
    sel = np.nonzero((age >= TRAIL) & (age < life))[0]
    a = age[sel]
    env = np.sin(np.pi * (a + 0.5) / life) ** 0.8
    acc.fill(0)
    w, h = NX * SCALE, NY * SCALE
    for j in range(TRAIL):                               # segment (a-j-1 → a-j), de plus en plus pâle
        p1, p0 = traj[a - j, sel], traj[a - j - 1, sel]
        fade = env * (1 - j / TRAIL)
        for s in (0.0, 0.33, 0.66):
            p = p0 + (p1 - p0) * s
            x = (p[:, 0] + 0.5) * SCALE - 0.5
            y = (p[:, 1] + 0.5) * SCALE - 0.5
            m = (x >= 0) & (x < w - 1) & (y >= 0) & (y < h - 1)      # NaN (traceur mort) → faux
            _splat(acc, x[m], y[m], fade[m], w)
    np.multiply(acc, -0.55, out=acc)
    np.exp(acc, out=acc)
    np.subtract(1, acc, out=acc)
    return acc.reshape(h, w)


def _splat(acc: np.ndarray, x: np.ndarray, y: np.ndarray, e: np.ndarray, w: int) -> None:
    """Dépôt bilinéaire de poids `e` aux positions (x, y) dans le tampon plat `acc`."""
    x0, y0 = x.astype(np.int32), y.astype(np.int32)
    fx, fy = x - x0, y - y0
    base = y0 * w + x0
    np.add.at(acc, base, e * (1 - fx) * (1 - fy))
    np.add.at(acc, base + 1, e * fx * (1 - fy))
    np.add.at(acc, base + w, e * (1 - fx) * fy)
    np.add.at(acc, base + w + 1, e * fx * fy)


def overlay(mode: str, poly: np.ndarray, alpha: float, day: date, meta: dict) -> "Image.Image":
    """Plan coté (profil, corde, incidence), cartouche et légende : dessinés à ×2 puis réduits."""
    from PIL import Image, ImageDraw, ImageFont

    pal = PALETTE[mode]
    S = 2                                                # suréchantillonnage du dessin
    Wd, Hd = OUT_W * S, OUT_H * S
    im = Image.new("RGBA", (Wd, Hd), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = SCALE * S

    def P(x, y):                                         # maille → pixel de dessin
        return ((x + 0.5) * k, (y + 0.5) * k)

    def rgba(h, a=255):
        return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) + (a,)

    mono = lambda px: ImageFont.truetype(str(FONTS / "IBMPlexMono-Regular.ttf"), px * S)
    ink, muted, line, bg = pal["ink"], pal["muted"], pal["line"], pal["bg"]
    lw = 2 * S

    # profil : plein (fond) et contour net
    pts = [P(x, y) for x, y in poly]
    d.polygon(pts, fill=rgba(bg), outline=None)
    d.line(pts + [pts[0]], fill=rgba(ink), width=int(2.2 * S), joint="curve")

    a = math.radians(alpha)
    ux, uy = math.cos(a), math.sin(a)                    # direction de la corde (y vers le bas)
    nx_, ny_ = -uy, ux                                   # normale côté intrados (vers le bas)
    le = np.array([LE_X, LE_Y], float)
    te = le + CHORD * np.array([ux, uy])

    def dashed(p, q, on=7, off=7, width=1, col=muted, alpha_=255):
        p, q = np.array(p, float), np.array(q, float)
        L = np.linalg.norm(q - p); u = (q - p) / L
        s = 0.0
        while s < L:
            e = min(s + on * S, L)
            d.line([tuple(p + u * s), tuple(p + u * e)], fill=rgba(col, alpha_), width=width * S)
            s = e + off * S

    # corde (trait mixte) et référence horizontale de l'écoulement
    dashed(P(*(le - 8 * np.array([ux, uy]))), P(*(te + 10 * np.array([ux, uy]))), 10, 5, 1, ink, 150)
    dashed(P(*le), P(*(le + np.array([CHORD * 0.62, 0]))), 4, 6, 1, muted)
    # arc d'incidence
    r = CHORD * 0.55 * k
    cxp, cyp = P(*le)
    d.arc([cxp - r, cyp - r, cxp + r, cyp + r], 0, alpha, fill=rgba(muted), width=lw // 2 + 1)
    am = math.radians(alpha / 2)
    lab = mono(26)
    # « i » (incidence) : IBM Plex Mono n'a pas de lettres grecques
    d.text((cxp + (r + 10 * S) * math.cos(am), cyp + (r + 10 * S) * math.sin(am)), "i", font=lab,
           fill=rgba(muted), anchor="lm")

    # cote de la corde, décalée côté intrados
    off = 0.36 * CHORD
    A, B = le + off * np.array([nx_, ny_]), te + off * np.array([nx_, ny_])
    for e0, e1 in ((le, A), (te, B)):                    # lignes de rappel
        p0 = e0 + 6 * np.array([nx_, ny_]); p1 = e1 + 5 * np.array([nx_, ny_])
        d.line([P(*p0), P(*p1)], fill=rgba(muted), width=lw // 2 + 1)
    d.line([P(*A), P(*B)], fill=rgba(muted), width=lw // 2 + 1)
    for tip, sgn in ((A, 1), (B, -1)):                   # pointes ouvertes
        u = np.array([ux, uy]) * sgn
        for side in (-1, 1):
            q = tip + u * 4.5 + np.array([nx_, ny_]) * side * 2.2
            d.line([P(*tip), P(*q)], fill=rgba(muted), width=lw // 2 + 1)
    # valeur de la cote, dans l'axe de la ligne, sur un fond qui la détache
    txt = f"c = {CHORD}"
    f30 = mono(30)
    tw = int(d.textlength(txt, font=f30)) + 16 * S
    lab_im = Image.new("RGBA", (tw, 46 * S), rgba(bg, 0))
    ld = ImageDraw.Draw(lab_im)
    ld.rectangle([0, 9 * S, tw, 37 * S], fill=rgba(bg, 235))
    ld.text((tw / 2, 23 * S), txt, font=f30, fill=rgba(muted), anchor="mm")
    rot = lab_im.rotate(-alpha, resample=Image.BICUBIC, expand=True)
    mid = P(*((A + B) / 2))
    im.alpha_composite(rot, (int(mid[0] - rot.width / 2), int(mid[1] - rot.height / 2)))

    # bande de légende sous la simulation : ligne d'horizon puis texte
    y0 = NY * SCALE * S
    d.rectangle([0, y0, Wd, Hd], fill=rgba(bg))
    d.line([(0, y0), (Wd, y0)], fill=rgba(pal["ink"] if mode == "light" else pal["sun"]), width=int(1.5 * S))
    f_leg = mono(26)
    a_txt = f"{alpha:.1f}".replace(".", ",")
    legend = f"NACA {PROFILE} · i = {a_txt}° · Re {RE} · LBM D2Q9 · calcul du {day:%d.%m.%Y}"
    d.text((40 * S, y0 + BAND * S / 2), legend, font=f_leg, fill=rgba(muted), anchor="lm")
    # clé des couleurs, à droite
    xk = Wd - 40 * S
    for label, col in (("anti-horaire", pal["sun"]), ("horaire", pal["sky"])):
        tl = d.textlength(label, font=f_leg)
        d.text((xk, y0 + BAND * S / 2), label, font=f_leg, fill=rgba(muted), anchor="rm")
        xk -= tl + 14 * S
        d.rectangle([xk - 18 * S, y0 + BAND * S / 2 - 9 * S, xk, y0 + BAND * S / 2 + 9 * S], fill=rgba(col))
        xk -= 18 * S + 34 * S

    # cartouche
    f_c = mono(25)
    d.text((40 * S, 34 * S), f"WILSUNRISE / {sheet_no('flow')}", font=f_c, fill=rgba(pal["sun_text"]),
           anchor="lm", spacing=0)
    d.text((Wd - 40 * S, 34 * S), f"VORTICITÉ · {NX} × {NY} MAILLES · c = {CHORD}", font=f_c, fill=rgba(muted),
           anchor="rm")

    # cadre : bord 1 px (×1,9 à cette largeur) et coins arrondis
    rad = 11 * S
    d.rounded_rectangle([S, S, Wd - S - 1, Hd - S - 1], radius=rad, outline=rgba(line), width=2 * S)
    small = im.resize((OUT_W, OUT_H), Image.LANCZOS)
    mask = Image.new("L", (Wd, Hd), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, Wd - 1, Hd - 1], radius=rad, fill=255)
    return small, mask.resize((OUT_W, OUT_H), Image.LANCZOS)


class WebPStream:
    """Encodeur WebP animé alimenté image par image (API interne de Pillow, version fixée
    dans requirements.txt) : seules les données compressées restent en mémoire."""

    def __init__(self, size, quality: int, method: int = 4):
        from PIL import _webp

        self.enc = _webp.WebPAnimEncoder(size, 0, 0, False, 3, 5, False, False)   # boucle infinie
        self.quality, self.method, self.t = quality, method, 0

    def add(self, im, ms: int):
        self.enc.add(im.getim(), self.t, False, self.quality, 100, self.method)
        self.t += ms

    def close(self, path: Path) -> int:
        self.enc.add(None, self.t, False, self.quality, 100, 0)
        data = self.enc.assemble("", "", "")
        path.write_bytes(data)
        return len(data)


def render_stream(sim: dict, alpha: float, day: date, birth, traj, wscale: float, count: int,
                  out_dir: Path, quality: int, tracers: float = 1.0) -> dict:
    """Une passe : vorticité et traceurs calculés une fois par image, colorés pour les deux
    thèmes, envoyés aux deux encodeurs, puis oubliés. Tampons float32 de taille fixe."""
    from PIL import Image

    n = len(sim["frames"])
    H = NY * SCALE
    ctx = {}
    for mode in ("light", "dark"):
        ramp = RAMPS[mode]
        ov, corner = overlay(mode, sim["poly"], alpha, day, sim)
        ov = np.asarray(ov, np.float32)
        ctx[mode] = {
            "lut_neg": lut(ramp["neg"]), "lut_pos": lut(ramp["pos"]),
            "tr_col": hex_rgb(ramp["tracer"]), "tr_a": np.float32(ramp["tracer_a"] * tracers),
            "ov_rgb": ov[..., :3].copy(), "ov_a": ov[..., 3:4] / 255,
            "alpha": (np.asarray(corner, np.float32)).astype(np.uint8),
            "bg": hex_rgb(PALETTE[mode]["bg"]),
            "canvas": np.empty((OUT_H, OUT_W, 3), np.float32),
            "rgba": np.empty((OUT_H, OUT_W, 4), np.uint8),
            "enc": WebPStream((OUT_W, OUT_H), quality),
        }
    acc = np.zeros(H * OUT_W, np.float32)
    rgb = np.empty((H, OUT_W, 3), np.float32)
    ms = durations(count, FPS)
    t_render = 0.0
    for i in range(count):
        t0 = time.perf_counter()
        w = vorticity(sim["frames"][i])
        w_up = np.asarray(Image.fromarray(w).resize((OUT_W, H), Image.BICUBIC), np.float32)
        idx = (np.clip(np.abs(w_up) / wscale, 0, 1) ** 0.75 * 255).astype(np.uint8)
        neg = (w_up < 0)[..., None]
        tr = tracer_layer(birth, traj, i, n, acc)[..., None]
        for mode, c in ctx.items():
            np.copyto(rgb, np.where(neg, c["lut_neg"][idx], c["lut_pos"][idx]))
            a = tr * c["tr_a"]
            rgb *= 1 - a
            rgb += c["tr_col"] * a
            cv = c["canvas"]
            cv[:H] = rgb
            cv[H:] = c["bg"]
            cv *= 1 - c["ov_a"]
            cv += c["ov_rgb"] * c["ov_a"]
            np.clip(cv, 0, 255, out=cv)
            c["rgba"][..., :3] = cv
            c["rgba"][..., 3] = c["alpha"]
            t_render += time.perf_counter() - t0
            t0 = time.perf_counter()
            c["enc"].add(Image.fromarray(c["rgba"], "RGBA"), ms[i])
            c.setdefault("t_enc", 0.0)
            c["t_enc"] += time.perf_counter() - t0
            t0 = time.perf_counter()
        if i % 24 == 0:
            print(f"  image {i + 1}/{count}  pic mémoire {peak_mb():.0f} Mo", flush=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {"render_s": t_render}
    for mode, c in ctx.items():
        path = out_dir / f"flow-{mode}.webp"
        t0 = time.perf_counter()
        res[mode] = c["enc"].close(path)
        res[f"enc_{mode}_s"] = c["t_enc"] + time.perf_counter() - t0
        print(f"{path}  {res[mode] / 1e6:.2f} Mo  (encodage {res[f'enc_{mode}_s']:.0f} s)")
    return res


def peak_mb() -> float:
    """Pic de mémoire résidente du processus (ru_maxrss : octets sur macOS, Ko sous Linux)."""
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 1e6 if sys.platform == "darwin" else r / 1e3


def durations(n: int, fps: int) -> list[int]:
    return [round((i + 1) * 1000 / fps) - round(i * 1000 / fps) for i in range(n)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    ap.add_argument("--bench", type=int, default=0, help="mesure : N pas puis arrêt")
    ap.add_argument("--quality", type=int, default=45, help="WebP : 45 tient la boucle sous 5 Mo")
    ap.add_argument("--frames", type=int, default=0, help="essai : n'en rendre que N")
    ap.add_argument("--particles", type=int, default=8000, help="plus de traceurs = fichier plus lourd")
    ap.add_argument("--tracers", type=float, default=0.8, help="intensité des traceurs (0 = sans)")
    ap.add_argument("--out", type=Path, default=ASSETS, help="dossier des WebP (essais : ailleurs)")
    ap.add_argument("--cache", type=Path, help="réutilise/enregistre les champs simulés (.npz), pour régler le rendu")
    args = ap.parse_args()

    alpha = incidence(args.date)
    if args.bench:
        solid = polygon_mask(to_grid(naca_outline(PROFILE), alpha), NX, NY)
        sim = LBM(solid, U0, U0 * CHORD / RE)
        t0 = time.perf_counter()
        for _ in range(args.bench):
            sim.step()
        dt = time.perf_counter() - t0
        print(f"{args.bench} pas en {dt:.1f} s ({dt / args.bench * 1000:.1f} ms/pas)")
        return

    print(f"NACA {PROFILE}  α = {alpha:.2f}°  Re = {RE}  réseau {NX}×{NY}")
    if args.cache and args.cache.exists():
        z = np.load(args.cache)
        sim = {k: z[k] for k in z.files}
        sim = {k: (v.item() if v.ndim == 0 else v) for k, v in sim.items()}
    else:
        sim = simulate(alpha)
        if args.cache:
            np.savez(args.cache, **sim)
    print(f"[mém] après chargement/simulation : pic {peak_mb():.0f} Mo")
    print(f"simulation : {sim['steps']} pas en {sim['seconds']:.0f} s, période {sim['period']:.1f} pas, "
          f"boucle de {int(sim['span'])} pas en {FPS * SECONDS} images, écart de raccord "
          f"{sim['seam'] * 100:.2f} % de U (entre deux images voisines : {sim.get('frame_step', 0) * 100:.2f} %)")

    t0 = time.perf_counter()
    n = len(sim["frames"])
    birth, traj = advect(sim["frames"], sim["solid"], sim["span"] / n, n_part=args.particles)
    print(f"[mém] après advection des traceurs : pic {peak_mb():.0f} Mo")
    # échelle de couleur commune aux images : 99e centile de |ω| dans le sillage
    sample = np.concatenate([np.abs(vorticity(sim["frames"][i]))[:, LE_X + CHORD:].ravel() for i in range(0, n, 12)])
    wscale = float(np.percentile(sample, 99.0))
    t_adv = time.perf_counter() - t0

    meta = {
        "date": args.date.isoformat(), "profile": f"NACA {PROFILE}", "alpha_deg": round(alpha, 2), "reynolds": RE,
        "lattice": "D2Q9", "grid": [NX, NY], "chord_cells": CHORD, "u0": U0, "tau": round(sim["tau"], 4),
        "steps": sim["steps"], "period_steps": round(sim["period"], 1), "periods": PERIODS,
        "loop_steps": int(sim["span"]), "frames": n, "fps": FPS, "seam_pct_u0": round(sim["seam"] * 100, 2),
        "frame_step_pct_u0": round(float(sim.get("frame_step", 0)) * 100, 2),
        "sim_seconds": round(sim["seconds"], 1),
    }
    a_txt = f"{alpha:.1f}".replace(".", ",")
    meta["alt"] = (f"Simulation numérique de l'écoulement autour d'un profil NACA {PROFILE} à {a_txt}° "
                   f"d'incidence, Reynolds {RE}, méthode de Boltzmann sur réseau D2Q9 : allée de tourbillons "
                   f"de Kármán dans le sillage. Vorticité en bleu (sens horaire) et en orange (sens "
                   f"anti-horaire), traceurs advectés. Calcul du {args.date:%d.%m.%Y}.")
    # Garde-fou de poids : le contenu change avec l'incidence du jour ; si un WebP dépasse
    # 4,9 Mo, on refait le rendu à une qualité plus basse.
    for q in sorted({args.quality, 35, 25}, reverse=True):
        if q > args.quality:
            continue
        res = render_stream(sim, alpha, args.date, birth, traj, wscale, args.frames or n, args.out, q,
                            args.tracers)
        if max(res["light"], res["dark"]) <= 4.9e6:
            break
        print(f"WebP au-dessus de 4,9 Mo à la qualité {q} : nouveau rendu plus compressé")
    meta["webp_quality"] = q
    print(f"[mém] après rendu et encodage : pic {peak_mb():.0f} Mo")
    meta["webp_light_bytes"], meta["webp_dark_bytes"] = res["light"], res["dark"]
    meta["render_seconds"] = round(time.perf_counter() - t0, 1)
    print(f"traceurs {t_adv:.0f} s ; rendu et encodage total {meta['render_seconds']:.0f} s")
    if args.frames or args.out != ASSETS:
        return                                           # essai : ne touche ni assets/ ni data/
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "flow.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
