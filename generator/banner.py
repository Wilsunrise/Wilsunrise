"""Bannière du profil : le nom est un obstacle dans un vrai écoulement 2D.

Calcul (lancé à la main, pas chaque nuit : le résultat ne dépend pas de la date) :
- « Wilson Sevou » et la ligne de sous-titre sont mis en forme par HarfBuzz (crénage compris),
  puis leurs contours, exactement ceux qui sont dessinés, deviennent le masque solide du
  solveur Boltzmann sur réseau de generator/flow.py (D2Q9, BGK régularisée) ;
- l'air entre à gauche à vitesse uniforme ; après la mise en régime, le champ d'un instant est
  gardé : derrière les lettres, le sillage s'est mis à osciller ;
- environ 110 lignes de courant partent de l'entrée, régulièrement espacées (donc à débit égal),
  et sont intégrées (Runge-Kutta 4) dans ce champ : elles contournent les lettres et se
  troublent derrière.

Rendu : SVG animé, sans JavaScript ni ressource externe. Chaque ligne est un tracé fin, coloré
par la vitesse locale avec l'échelle de la voiture (bleu lent → rouge rapide, étalée sur les
mêmes percentiles). Des comètes avancent le long des tracés (stroke-dashoffset, boucle raccord) ;
avec prefers-reduced-motion, elles restent figées. Lettres en tracés vectoriels (IBM Plex Sans,
OFL) : aucune police embarquée.

Sorties : assets/banner.svg, data/banner.json.
Usage : python generator/banner.py [--steps N] [--out assets/banner.svg]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, FONTS, ROOT, esc  # noqa: E402
from flow import LBM  # noqa: E402

TZ = ZoneInfo("Europe/Paris")

# --------------------------------------------------------------------------- mise en page

W, H = 840, 260                      # viewBox, comme l'ancienne bannière (largeur du README)
NAME = "Wilson Sevou"
SUB = "simulation numérique — mécanique des fluides — thermique"
NAME_FONT, NAME_SIZE, NAME_TRACK = "IBMPlexSans-Bold.ttf", 88, 5.0
SUB_FONT, SUB_SIZE = "IBMPlexSans-Regular.ttf", 22
X0 = 56                              # marge gauche du texte
NAME_BASE, SUB_BASE = 124, 166       # lignes de base

INK = "#F2EEE6"                      # blanc cassé
SUB_INK = "#B4BDCC"
BG_TOP, BG_BOTTOM = "#0F1626", "#03050A"     # fond des rendus CFD : bleu nuit → noir

# Échelle de la voiture (generator/cfd3d/scene.js) et nœuds de percentiles (render_cfd.py, pKnots)
RAMP = ["#1a3cff", "#2484ff", "#12d4f0", "#2be07a", "#d8f03a", "#ffc21f", "#ff6a1a", "#ff1f2a"]
P_KNOTS = [0.02, 0.15, 0.4, 0.65, 0.88, 0.99]


class FlatPen(BasePen):
    """Contours aplatis en polygones (courbes échantillonnées), coordonnées déjà transformées."""

    def __init__(self, glyphset, tf):
        super().__init__(glyphset)
        self.tf, self.contours, self.cur, self.d = tf, [], [], []

    def _p(self, pt):
        return self.tf(*pt)

    def _moveTo(self, pt):
        self.cur = [self._p(pt)]
        x, y = self.cur[0]
        self.d.append(f"M{x:.1f} {y:.1f}")

    def _lineTo(self, pt):
        self.cur.append(self._p(pt))
        x, y = self.cur[-1]
        self.d.append(f"L{x:.1f} {y:.1f}")

    def _qCurveToOne(self, p1, p2):
        a, b, c = np.array(self._getCurrentPoint()), np.array(p1), np.array(p2)
        for t in np.linspace(0, 1, 9)[1:]:
            self.cur.append(self._p((1 - t) ** 2 * a + 2 * (1 - t) * t * b + t * t * c))
        (bx, by), (cx, cy) = self._p(p1), self._p(p2)
        self.d.append(f"Q{bx:.1f} {by:.1f} {cx:.1f} {cy:.1f}")

    def _curveToOne(self, p1, p2, p3):
        a, b, c, e = (np.array(p) for p in (self._getCurrentPoint(), p1, p2, p3))
        for t in np.linspace(0, 1, 11)[1:]:
            u = 1 - t
            self.cur.append(self._p(u**3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t**3 * e))
        (bx, by), (cx, cy), (ex, ey) = self._p(p1), self._p(p2), self._p(p3)
        self.d.append(f"C{bx:.1f} {by:.1f} {cx:.1f} {cy:.1f} {ex:.1f} {ey:.1f}")

    def _closePath(self):
        if len(self.cur) > 2:
            self.contours.append(np.array(self.cur, np.float64))
        self.cur = []
        self.d.append("Z")

    _endPath = _closePath


def shape_text(text: str, font_file: str, size: float, x0: float, base: float, track: float = 0.0):
    """Texte mis en forme (HarfBuzz, crénage) → (tracé SVG, polygones, largeur).

    track : interlettrage ajouté, en unités du viewBox (l'air doit pouvoir passer entre les lettres)."""
    blob = hb.Blob.from_file_path(str(FONTS / font_file))
    face = hb.Face(blob)
    font = hb.Font(face)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})
    tt = TTFont(FONTS / font_file)
    gs, order, s = tt.getGlyphSet(), tt.getGlyphOrder(), size / face.upem
    pen_x, d, polys = 0.0, [], []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        gx, gy = pen_x + pos.x_offset, pos.y_offset
        tf = lambda x, y, gx=gx, gy=gy: (x0 + (gx + x) * s, base - (gy + y) * s)
        pen = FlatPen(gs, tf)
        gs[order[info.codepoint]].draw(pen)
        d += pen.d
        polys += pen.contours
        pen_x += pos.x_advance + track / s
    return "".join(d), polys, pen_x * s - track


# --------------------------------------------------------------------------- masque et calcul

CELL = 1.0                       # mailles par unité du viewBox
PAD_L, PAD_R, PAD_Y = 110, 130, 60   # domaine de calcul plus grand que l'image (entrée, sortie, haut/bas)
U0 = 0.08                        # vitesse amont (réseau)
RE = 500                         # Reynolds sur la hauteur des capitales
MARGIN = 2.0                     # les lignes restent à distance des lettres (unités)
STEPS = 26000                    # ≈ 2 traversées du domaine
DSEP = 5.2                       # écart entre lignes de courant voisines (unités)


def to_cells(x, y):
    return (x + PAD_L) * CELL, (y + PAD_Y) * CELL


def rasterize(polys, nx: int, ny: int) -> np.ndarray:
    """Remplissage pair-impair des contours, centres de mailles, sur la boîte de chaque contour."""
    inside = np.zeros((ny, nx), bool)
    for poly in polys:
        px, py = to_cells(poly[:, 0], poly[:, 1])
        x_lo, x_hi = max(int(px.min()) - 1, 0), min(int(px.max()) + 2, nx)
        y_lo, y_hi = max(int(py.min()) - 1, 0), min(int(py.max()) + 2, ny)
        yy, xx = np.mgrid[y_lo:y_hi, x_lo:x_hi].astype(np.float64) + 0.5
        part = np.zeros(yy.shape, bool)
        x1, y1 = np.roll(px, -1), np.roll(py, -1)
        for a, b, c, e in zip(px, py, x1, y1):
            if b == e:
                continue
            cond = (yy >= min(b, e)) & (yy < max(b, e))
            xi = a + (yy - b) * (c - a) / (e - b)
            part ^= cond & (xx < xi)
        inside[y_lo:y_hi, x_lo:x_hi] ^= part
    return inside


def solve(solid: np.ndarray, height: float, steps: int):
    nu = U0 * height * CELL / RE
    sim = LBM(solid, U0, nu)
    t0 = time.perf_counter()
    for k in range(steps):
        sim.step()
        if k and k % 2000 == 0:
            print(f"  pas {k}/{steps}  {time.perf_counter() - t0:.0f} s", flush=True)
    _, ux, uy = sim.macro()
    ux, uy = ux.astype(np.float64), uy.astype(np.float64)
    ux[solid] = uy[solid] = 0
    return ux, uy, sim.tau, time.perf_counter() - t0


# --------------------------------------------------------------------------- lignes de courant

class Field:
    """Vitesse interpolée (bilinéaire) en un point du viewBox, en unités de U0."""

    def __init__(self, ux: np.ndarray, uy: np.ndarray, solid: np.ndarray):
        self.ux, self.uy, self.solid = ux / U0, uy / U0, solid
        self.ny, self.nx = solid.shape

    def vel(self, x: float, y: float) -> tuple[float, float]:
        cx, cy = to_cells(x, y)
        fx, fy = cx - 0.5, cy - 0.5
        i, j = int(math.floor(fx)), int(math.floor(fy))
        if not (0 <= i < self.nx - 1 and 0 <= j < self.ny - 1):
            return 0.0, 0.0
        tx, ty = fx - i, fy - j
        ux, uy = self.ux, self.uy
        u = (ux[j, i] * (1 - tx) + ux[j, i + 1] * tx) * (1 - ty) + (ux[j + 1, i] * (1 - tx) + ux[j + 1, i + 1] * tx) * ty
        v = (uy[j, i] * (1 - tx) + uy[j, i + 1] * tx) * (1 - ty) + (uy[j + 1, i] * (1 - tx) + uy[j + 1, i + 1] * tx) * ty
        return float(u), float(v)

    def blocked(self, x: float, y: float) -> bool:
        cx, cy = to_cells(x, y)
        return bool(self.solid[int(cy), int(cx)])


class EvenLines:
    """Lignes de courant régulièrement espacées (Jobard et Lefer, 1997).

    Une ligne part d'une graine et est intégrée dans les deux sens (RK4, pas d'abscisse curviligne
    constant) ; elle s'arrête au bord de l'image, contre une lettre, là où l'air est presque arrêté,
    ou dès qu'elle passe à moins de dtest d'une autre ligne (ou d'elle-même, dans un tourbillon).
    Graines : d'abord le long du bord d'entrée, puis de part et d'autre de chaque ligne acceptée,
    à dsep. Les lignes couvrent ainsi tout l'écoulement, sillage compris, avec une densité régulière.
    """

    def __init__(self, field: Field, dsep: float, h: float = 0.5, min_len: float = 40.0):
        self.f, self.dsep, self.dtest, self.h, self.min_len = field, dsep, 0.5 * dsep, h, min_len
        self.grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
        self.lines: list[tuple[np.ndarray, np.ndarray]] = []

    def _key(self, x, y):
        return int(math.floor(x / self.dsep)), int(math.floor(y / self.dsep))

    def _near(self, x, y, d, grid) -> bool:
        gx, gy = self._key(x, y)
        d2 = d * d
        for i in (gx - 1, gx, gx + 1):
            for j in (gy - 1, gy, gy + 1):
                for px, py, *_ in grid.get((i, j), ()):
                    if (px - x) ** 2 + (py - y) ** 2 < d2:
                        return True
        return False

    def _dir(self, x, y, sign):
        u, v = self.f.vel(x, y)
        n = math.hypot(u, v)
        return (sign * u / n, sign * v / n) if n > 0.02 else None

    def _half(self, x, y, sign, own):
        pts, h = [], self.h
        s = 0.0
        while s < 3000:
            k1 = self._dir(x, y, sign)
            if k1 is None:
                break
            k2 = self._dir(x + h / 2 * k1[0], y + h / 2 * k1[1], sign)
            if k2 is None:
                break
            k3 = self._dir(x + h / 2 * k2[0], y + h / 2 * k2[1], sign)
            if k3 is None:
                break
            k4 = self._dir(x + h * k3[0], y + h * k3[1], sign)
            if k4 is None:
                break
            x += h / 6 * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
            y += h / 6 * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
            s += h
            if not (-2 <= x <= W + 2 and -2 <= y <= H + 2) or self.f.blocked(x, y):
                break
            if self._near(x, y, self.dtest, self.grid):
                break
            # boucle sur elle-même : points de la ligne vieux de plus de 3 dsep
            gx, gy = self._key(x, y)
            if any((px - x) ** 2 + (py - y) ** 2 < self.dtest ** 2 and abs(ps - sign * s) > 3 * self.dsep
                   for i in (gx - 1, gx, gx + 1) for j in (gy - 1, gy, gy + 1)
                   for px, py, ps in own.get((i, j), ())):
                break
            pts.append((x, y))
            own.setdefault((gx, gy), []).append((x, y, sign * s))
        return pts

    def trace(self, x, y) -> bool:
        if not (0 <= x <= W and 0 <= y <= H) or self.f.blocked(x, y) or self._near(x, y, 0.9 * self.dsep, self.grid):
            return False
        own = {self._key(x, y): [(x, y, 0.0)]}
        back = self._half(x, y, -1, own)
        fwd = self._half(x, y, +1, own)
        p = np.array(back[::-1] + [(x, y)] + fwd)
        if len(p) * self.h < self.min_len:
            return False
        for px, py in p:
            self.grid.setdefault(self._key(px, py), []).append((px, py))
        spd = np.array([math.hypot(*self.f.vel(px, py)) for px, py in p])
        self.lines.append((p, spd))
        return True

    def run(self) -> list[tuple[np.ndarray, np.ndarray]]:
        queue = [(1.0, float(y)) for y in np.arange(self.dsep / 2, H, self.dsep)]
        k = 0
        while k < len(queue):
            if self.trace(*queue[k]):
                p = self.lines[-1][0]
                for a in range(0, len(p) - 1, max(1, int(self.dsep / self.h))):
                    t = p[a + 1] - p[a]
                    n = np.array([-t[1], t[0]]) / (math.hypot(*t) or 1)
                    for sgn in (1, -1):
                        c = p[a] + sgn * self.dsep * n
                        queue.append((float(c[0]), float(c[1])))
            k += 1
        return self.lines


def rdp(p: np.ndarray, eps: float) -> np.ndarray:
    """Ramer-Douglas-Peucker (indices gardés), itératif."""
    keep = np.zeros(len(p), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = p[i], p[j]
        ab = b - a
        n = math.hypot(*ab) or 1.0
        seg = p[i + 1:j] - a
        d = np.abs(ab[0] * seg[:, 1] - ab[1] * seg[:, 0]) / n
        k = int(np.argmax(d))
        if d[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return np.nonzero(keep)[0]


def hex_rgb(h: str) -> np.ndarray:
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float)


RAMP_RGB = np.stack([hex_rgb(c) for c in RAMP])


def ramp(t: float) -> np.ndarray:
    t = min(max(t, 0.0), 1.0) * (len(RAMP) - 1)
    i = min(int(t), len(RAMP) - 2)
    return RAMP_RGB[i] + (RAMP_RGB[i + 1] - RAMP_RGB[i]) * (t - i)


def level(s: float, q: np.ndarray) -> float:
    if s <= q[0]:
        return 0.0
    for i in range(1, len(q)):
        if s < q[i]:
            return (i - 1 + (s - q[i - 1]) / (q[i] - q[i - 1])) / (len(q) - 1)
    return 1.0


def stops_for(pts: np.ndarray, spd: np.ndarray, q: np.ndarray, tol: float = 20.0):
    """Arrêts d'un dégradé horizontal (x de 0 à W) qui suit la couleur le long de la ligne.

    Les lignes vont de gauche à droite : la couleur est une fonction de x (moyenne par tranche de
    4 unités), puis on ne garde que les arrêts nécessaires (écart de couleur < tol, sur 255)."""
    xs = np.arange(0, W + 4, 4.0)
    idx = np.clip(np.searchsorted(xs, pts[:, 0]), 0, len(xs) - 1)
    lv = np.full(len(xs), np.nan)
    for k in np.unique(idx):
        lv[k] = level(float(spd[idx == k].mean()), q)
    ok = ~np.isnan(lv)
    lv = np.interp(np.arange(len(xs)), np.nonzero(ok)[0], lv[ok])
    cols = np.stack([ramp(v) for v in lv])
    keep = [0]
    while keep[-1] < len(xs) - 1:
        i, j = keep[-1], keep[-1] + 1
        while j + 1 < len(xs):           # étend tant que l'interpolation linéaire reste fidèle
            t = (np.arange(i, j + 2) - i) / (j + 1 - i)
            approx = cols[i] + t[:, None] * (cols[j + 1] - cols[i])
            if np.abs(approx - cols[i:j + 2]).max() > tol:
                break
            j += 1
        keep.append(j)
    return [(xs[k] / W, "#%02x%02x%02x" % tuple(int(round(c)) for c in cols[k])) for k in keep]


# --------------------------------------------------------------------------- SVG

PER = 340.0          # motif des comètes le long d'une ligne (unités) : une comète tous les 340
TAIL, HEAD = 70.0, 9.0
FADE, FADE_TO = 60.0, 0.22   # atténuation des lignes sur les 60 dernières unités, jusqu'à 22 %
HALO = "#0A0F1C"
PACE = 75.0          # unités/s d'une comète dans l'air à U0 : sa vitesse suit celle de sa ligne


def num(v: float) -> str:
    t = f"{v:.1f}".rstrip("0").rstrip(".")
    t = t.replace("0.", ".", 1) if t.startswith(("0.", "-0.")) else t
    return t if t not in ("", "-") else "0"


def rel_path(p: np.ndarray) -> str:
    """Tracé relatif compact (« M x y l dx dy… »), coordonnées arrondies au dixième."""
    q = np.round(p * 10).astype(int)
    out = f"M{num(q[0, 0] / 10)} {num(q[0, 1] / 10)}l"
    prev = None
    for dx, dy in np.diff(q, axis=0):
        for v in (dx, dy):
            t = num(v / 10)
            if prev is not None and not t.startswith("-") and not (t.startswith(".") and "." in prev):
                out += " "
            out += t
            prev = t
    return out


def build_svg(name_d, sub_d, lines, alt) -> str:
    """lines : (tracé, arrêts du dégradé, phase dans [0, 1), durée d'un motif en s)."""
    grads, paths, groups = [], [], []
    for i, (d, stops, phase, dur) in enumerate(lines):
        st = "".join(f'<stop offset="{o:.3f}" stop-color="{c}"/>' for o, c in stops)
        grads.append(f'<linearGradient id="g{i}" gradientUnits="userSpaceOnUse" x2="{W}">{st}</linearGradient>')
        paths.append(f'<path id="l{i}" d="{d}" stroke="url(#g{i})"/>')
        groups.append(f'<g style="stroke-dashoffset:{phase * PER:.0f};--d:{-phase * dur:.2f}s;--t:{dur:.2f}s">'
                      f'<use href="#l{i}" class="b"/><use href="#l{i}" class="t"/>'
                      f'<use href="#l{i}" class="m"/><use href="#l{i}" class="h"/></g>')
    css = (
        # sur les <use> : le clone hérite de fill et stroke-* (une règle sur le <path> de <defs> ne l'atteint pas)
        "use{fill:none;stroke-linecap:round;stroke-linejoin:round}"
        ".b{stroke-width:.7px;opacity:.45}"
        f".t{{stroke-width:1.1px;opacity:.35;stroke-dasharray:{TAIL:g} {PER - TAIL:g}}}"
        f".m{{stroke-width:1.5px;opacity:.65;stroke-dasharray:0 {TAIL / 2:g} {TAIL / 2:g} {PER - TAIL:g}}}"
        f".h{{stroke-width:2.4px;stroke-dasharray:0 {TAIL - HEAD:g} {HEAD:g} {PER - TAIL:g}}}"
        "@media (prefers-reduced-motion:no-preference){.t,.m,.h{animation-name:f;"
        "animation-duration:var(--t);animation-delay:var(--d);animation-timing-function:linear;"
        "animation-iteration-count:infinite}}"
        f"@keyframes f{{from{{stroke-dashoffset:{PER:g}}}to{{stroke-dashoffset:0}}}}"
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-labelledby="t">'
        f'<title id="t">{esc(alt)}</title>'
        f"<style>{css}</style>"
        f'<defs><linearGradient id="bg" x2="0" y2="1"><stop offset="0" stop-color="{BG_TOP}"/>'
        f'<stop offset="1" stop-color="{BG_BOTTOM}"/></linearGradient>'
        # bas de l'image : lignes atténuées, pour toucher le haut sombre de la voiture sans couture
        f'<linearGradient id="fg" x2="0" y2="1"><stop offset="{1 - FADE / H:.3f}" stop-color="#fff"/>'
        f'<stop offset="1" stop-color="#fff" stop-opacity="{FADE_TO}"/></linearGradient>'
        f'<mask id="fm"><rect width="{W}" height="{H}" fill="url(#fg)"/></mask>'
        + "".join(grads) + "".join(paths) +
        "</defs>"
        f'<rect width="{W}" height="{H}" fill="url(#bg)"/>'
        + '<g mask="url(#fm)">' + "".join(groups) + "</g>" +
        # liseré de la couleur du fond sous les lettres (paint-order) : le texte se détache des lignes
        f'<g stroke="{HALO}" stroke-linejoin="round" paint-order="stroke">'
        f'<path d="{name_d}" fill="{INK}" stroke-width="5"/>'
        f'<path d="{sub_d}" fill="{SUB_INK}" stroke-width="4"/></g>'
        "</svg>"
    )


# --------------------------------------------------------------------------- principal

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=STEPS)
    ap.add_argument("--dsep", type=float, default=DSEP)
    ap.add_argument("--out", type=Path, default=ASSETS / "banner.svg")
    ap.add_argument("--field", type=Path, help="champ déjà calculé (.npz), pour les essais de rendu")
    args = ap.parse_args()

    name_d, name_polys, name_w = shape_text(NAME, NAME_FONT, NAME_SIZE, X0, NAME_BASE, NAME_TRACK)
    sub_d, sub_polys, sub_w = shape_text(SUB, SUB_FONT, SUB_SIZE, X0 + 2, SUB_BASE)
    nx, ny = int((W + PAD_L + PAD_R) * CELL), int((H + 2 * PAD_Y) * CELL)

    # Lettres pleines (trous des o, e… bouchés : de l'air enfermé ne compte pas), puis une marge.
    # Le sous-titre est un obstacle aussi, épaissi davantage : les lignes passent autour, pas au travers.
    name_m = ndimage.binary_fill_holes(rasterize(name_polys, nx, ny))
    sub_m = ndimage.binary_fill_holes(rasterize(sub_polys, nx, ny))
    disk = lambda r: (np.hypot(*np.mgrid[-r:r + 1, -r:r + 1]) <= r)
    wall = ndimage.binary_dilation(name_m, disk(int(MARGIN * CELL)))
    wall |= ndimage.binary_closing(ndimage.binary_dilation(sub_m, disk(int(2 * CELL))), disk(int(4 * CELL)))
    solid = wall.copy()
    cap = NAME_SIZE * 0.698          # hauteur des capitales de Plex Sans (698/1000)

    if args.field and args.field.exists():
        z = np.load(args.field)
        ux, uy, tau, secs = z["ux"], z["uy"], float(z["tau"]), float(z["secs"])
    else:
        print(f"Calcul : {nx} × {ny} mailles, {args.steps} pas, Re {RE}")
        ux, uy, tau, secs = solve(solid, cap, args.steps)
        if args.field:
            np.savez_compressed(args.field, ux=ux, uy=uy, tau=tau, secs=secs)

    lines_raw = EvenLines(Field(ux, uy, solid), args.dsep).run()
    q = np.quantile(np.concatenate([sp for _, sp in lines_raw]), P_KNOTS)

    rng = np.random.default_rng(1952)
    lines = []
    for p, sp in lines_raw:
        k = rdp(p, 0.3)
        dur = PER / (PACE * max(float(sp.mean()), 0.08))
        lines.append((rel_path(p[k]), stops_for(p, sp, q), float(rng.random()), dur))

    alt = ("Wilson Sevou, étudiant ingénieur à l'ESTIA : simulation numérique, mécanique des fluides, "
           "thermique. Le nom est un obstacle dans un écoulement d'air calculé (Boltzmann sur réseau, "
           f"Reynolds {RE}) : {len(lines)} lignes de courant, colorées du bleu (air lent) au rouge "
           "(air rapide), contournent les lettres et se troublent dans leur sillage.")
    svg = build_svg(name_d, sub_d, lines, alt)
    args.out.write_text(svg, encoding="utf-8")

    info = {
        "date": datetime.now(TZ).date().isoformat(),
        "grid": [nx, ny], "cells_per_unit": CELL, "steps": args.steps, "u0": U0, "re": RE,
        "re_length": "hauteur des capitales", "tau": round(tau, 4), "seconds": round(secs, 1),
        "lines": len(lines), "speed_knots_over_u0": [round(float(v), 3) for v in q],
        "svg_bytes": len(svg.encode()), "alt": alt,
    }
    (ROOT / "data" / "banner.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{args.out.name} : {len(svg.encode()) / 1024:.1f} Ko, {len(lines)} lignes, "
          f"calcul {secs:.0f} s, τ = {tau:.3f}")


if __name__ == "__main__":
    main()
