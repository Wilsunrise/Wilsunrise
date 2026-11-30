"""Bannière du profil : le nom est un obstacle dans un vrai écoulement 2D.

Calcul (lancé à la main sur GitHub Actions, jamais sur un portable ; le résultat ne dépend pas de la date) :
- « Wilson Sevou » et la ligne de sous-titre sont mis en forme par HarfBuzz (crénage compris),
  puis leurs contours, exactement ceux qui sont dessinés, deviennent le masque solide du
  solveur Boltzmann sur réseau de generator/banner_lbm.py (D2Q9, BGK régularisée, numba parallèle) ;
- grille fine : 3 mailles par unité du viewBox, un jambage des lettres fait une quarantaine de mailles ;
- l'air entre à gauche à vitesse uniforme ; après la mise en régime, la vitesse est moyennée dans le temps
  (le sillage oscillant devient son écoulement moyen ; les tourbillons qui restent en place restent) ;
- première ligne de chaque lettre : le contour exact du glyphe décalé de 0,9 unité, coupé aux points d'arrêt et de
  décollement ; puis lignes de courant à espacement variable (Jobard et Lefer, 1997, avec une densité locale),
  semées autour de cette couche de paroi : elles s'éloignent des lettres et se libèrent avec la distance.

Rendu : SVG animé, sans JavaScript ni ressource externe. Chaque ligne est un tracé fin, coloré
par la vitesse locale avec l'échelle de la voiture (bleu lent → rouge rapide ; mêmes nœuds de vitesse
que la première bannière). Les dégradés sont mutualisés entre lignes de couleurs voisines. Des comètes
avancent le long des tracés (stroke-dashoffset, boucle raccord), sur 55 lignes au plus, les plus visibles :
le reste est fixe, pour que le navigateur ait peu à redessiner ; avec prefers-reduced-motion, elles restent figées. Lettres en tracés vectoriels (IBM Plex Sans, OFL) : aucune police embarquée.

Sorties : assets/banner.svg, data/banner.json.
Usage : python generator/banner.py [--cell 3] [--field champ.npz] [--out assets/banner.svg]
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
import banner_lbm  # noqa: E402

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

CELL = 3.0                       # mailles par unité du viewBox (entier) : un jambage de Plex Bold (≈ 13 unités) fait ≈ 40 mailles
PAD_L, PAD_R, PAD_Y = 70, 110, 50    # domaine de calcul plus grand que l'image (entrée, sortie, haut/bas)
U0 = 0.10                        # vitesse amont (réseau) : Mach 0,17
RE = 500                         # Reynolds sur la hauteur des capitales (comme la première bannière)
INLET_RAMP = 1500                # pas de montée de la vitesse d'entrée, à 1 maille par unité (× CELL)
TRAVERSALS = 3.0                 # durée du calcul, en traversées du domaine à U0
AVG_FROM = 1.4                   # moyenne temporelle à partir de 1,4 traversée (le sillage oscille déjà), jusqu'à la fin
MARGIN = 0.35                    # obstacle du calcul : les lettres exactes, plus une maille (unités)
SUB_GROW, SUB_CLOSE = 1.6, 4.0   # sous-titre : épaissi puis fermé en une seule bande (unités)
LIMIT = 150_000                  # poids maximal du SVG (octets)
DENS = 1.8                       # facteur d'espacement : lignes lâches, fond calme (relevé seulement si le SVG dépasse LIMIT)

# Espacement des lignes de courant (unités) : serré contre les lettres, plus lâche avec la distance,
# resserré dans le sillage du nom, lâche autour du sous-titre (lisibilité).
DS_NEAR, DS_SLOPE, DS_FAR = 2.0, 0.16, 3.0   # contre les lettres, pente, et loin (tout est multiplié par l'échelle d'ajustement)
DS_SUB, DS_SUB_SLOPE = 3.0, 0.2
DS_WAKE = 2.8                    # dans le sillage du nom
DS_BEHIND = 5.0                  # juste derrière le sous-titre : peu de lignes, pour qu'il reste lisible
SUB_KEEP = 2.6                   # les lignes restent à plus de 2,6 unités des lettres du sous-titre (le champ, lui, est inchangé)
WALL_GAP = 0.9                   # première ligne de chaque lettre : sur le contour exact décalé de 0,9 unité
WALL_ALIGN = 0.55                # elle s'interrompt où l'air quitte la paroi (|u·t| < 0,55 |u| : arrêt, décollement)
WALL_MIN = 5.0                   # longueur minimale d'un tronçon de paroi (unités)
WALL_PROBE = 4.0                 # couleur de la ligne de paroi : vitesse de l'air qui longe la lettre, lue 4 unités plus au large
# Répartition des couleurs de la bannière du 30.11.2026 (champ instantané, sur main) : part de la longueur des lignes
# sous chaque nœud de l'échelle (niveaux 0, 1/5 … 1). Les nœuds de vitesse sont recalés sur les lignes de chaque
# rendu pour retrouver exactement ces parts (autant de rouge et de jaune), quel que soit le champ.
LEVEL_SHARE = [0.017, 0.155, 0.401, 0.546, 0.804, 0.995]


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


def edt_units(mask: np.ndarray) -> np.ndarray:
    """Distance (unités du viewBox) de chaque maille à la plus proche maille vraie du masque."""
    return ndimage.distance_transform_edt(~mask) / CELL


def build_masks(name_polys, sub_polys, nx: int, ny: int):
    """Solide du calcul, et distances (unités) aux contours du nom et du sous-titre.

    Lettres pleines (trous des o, e… bouchés : de l'air enfermé ne compte pas), puis une marge.
    Le sous-titre est un obstacle aussi, épaissi puis fermé : les lignes passent autour, pas au travers.
    Les dilatations se font par distance euclidienne (plus rapides que des éléments structurants de
    plusieurs dizaines de mailles sur cette grille)."""
    name_m = ndimage.binary_fill_holes(rasterize(name_polys, nx, ny))
    sub_m = ndimage.binary_fill_holes(rasterize(sub_polys, nx, ny))
    d_name, d_sub = edt_units(name_m), edt_units(sub_m)
    grown = d_sub <= SUB_GROW
    closed = ndimage.distance_transform_edt(edt_units(grown) <= SUB_CLOSE) / CELL > SUB_CLOSE   # fermeture = dilatation puis érosion
    return (d_name <= MARGIN) | closed, d_name, d_sub


def solve(solid: np.ndarray, height: float, steps: int, avg_from: int):
    nu = U0 * height * CELL / RE
    mean: dict = {}
    ux, uy, tau, secs = banner_lbm.solve(
        solid, U0, nu, steps, int(INLET_RAMP * CELL),
        report=lambda n, s: print(f"  pas {n}/{steps}  {s:.0f} s", flush=True),
        avg_from=avg_from, mean=mean)
    return ux, uy, tau, secs, mean


# --------------------------------------------------------------------------- lignes de courant

class Field:
    """Vitesse interpolée (bilinéaire) en un point du viewBox, en unités de U0."""

    def __init__(self, ux: np.ndarray, uy: np.ndarray, solid: np.ndarray):
        self.ux, self.uy, self.solid = (ux / U0).astype(np.float32), (uy / U0).astype(np.float32), solid
        self.ny, self.nx = solid.shape

    def vel(self, x: float, y: float) -> tuple[float, float]:
        cx, cy = to_cells(x, y)
        fx, fy = cx - 0.5, cy - 0.5
        i, j = int(math.floor(fx)), int(math.floor(fy))
        if not (0 <= i < self.nx - 1 and 0 <= j < self.ny - 1):
            return 0.0, 0.0
        tx, ty = fx - i, fy - j
        a, b = self.ux.item, self.uy.item
        u = (a(j, i) * (1 - tx) + a(j, i + 1) * tx) * (1 - ty) + (a(j + 1, i) * (1 - tx) + a(j + 1, i + 1) * tx) * ty
        v = (b(j, i) * (1 - tx) + b(j, i + 1) * tx) * (1 - ty) + (b(j + 1, i) * (1 - tx) + b(j + 1, i + 1) * tx) * ty
        return u, v

    def blocked(self, x: float, y: float) -> bool:
        cx, cy = to_cells(x, y)
        return bool(self.solid.item(int(cy), int(cx)))


def disturbance(field: Field) -> np.ndarray:
    """Perturbation de l'écoulement (0 : uniforme, 1 : très perturbé), sur une grille d'une maille par unité."""
    s = int(CELL)
    ny, nx = field.ux.shape[0] // s, field.ux.shape[1] // s
    dev = np.hypot(field.ux - 1.0, field.uy)
    dev = ndimage.gaussian_filter(dev[:ny * s, :nx * s].reshape(ny, s, nx, s).mean((1, 3)), 2.0)
    return np.clip((dev - 0.06) / 0.3, 0, 1)


def density_map(wk: np.ndarray, d_name: np.ndarray, d_sub: np.ndarray, scale: float, sub_end: float) -> np.ndarray:
    """Espacement local des lignes (unités), sur une grille d'une maille par unité du viewBox.

    Serré contre les lettres et dans le sillage du nom ; plus lâche avec la distance et autour du
    sous-titre (lisibilité). `scale` multiplie le tout : c'est ce qui sert à tenir le poids maximal du SVG
    (les lignes naissent près des lettres et traversent l'image : le poids suit leur nombre)."""
    s = int(CELL)
    sub = lambda a: a[s // 2::s, s // 2::s]
    ds = np.minimum(DS_FAR, DS_NEAR + DS_SLOPE * sub(d_name))
    ds = np.minimum(ds, DS_SUB + DS_SUB_SLOPE * sub(d_sub))
    wake = DS_FAR - (DS_FAR - DS_WAKE) * wk
    wake = np.where(sub(d_sub) < 14, DS_FAR, wake)
    ds = np.minimum(ds, wake)
    ny, nx = ds.shape
    xs, ys = (np.arange(nx) - PAD_L)[None, :], (np.arange(ny) - PAD_Y)[:, None]
    behind = (xs > sub_end - 8) & (np.abs(ys - (SUB_BASE - 6)) < 22)       # zone derrière le sous-titre
    return scale * np.where(behind, np.maximum(ds, DS_BEHIND), ds)


def wall_lines(name_polys, field: Field, gap: float, h: float = 0.35):
    """Première ligne de courant de chaque lettre : le contour exact du glyphe, décalé de `gap`.

    Près d'une paroi, les lignes de courant lui sont parallèles (la paroi en est une) : la ligne la plus
    proche suit le contour, et ne s'en écarte qu'aux points d'arrêt et de décollement. Le contour décalé
    (shapely, joints arrondis) est échantillonné tous les `h` ; on garde les tronçons où la vitesse locale
    est alignée sur le contour (|u·t| ≥ WALL_ALIGN |u|), orientés dans le sens de l'air ; le tronçon
    s'arrête là où l'air ralentit jusqu'à l'arrêt, se retourne (recirculation) ou part vers le large.
    Couleur : la vitesse de l'air qui longe la lettre, lue WALL_PROBE unités plus au large (à 0,9 unité de
    la paroi, l'air est presque arrêté : la ligne serait bleue partout, comme un liseré)."""
    import shapely
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    rings = [Polygon(c).buffer(0) for c in name_polys]
    outer = [r for i, r in enumerate(rings)
             if not any(j != i and o.area > r.area and o.contains(r.representative_point()) for j, o in enumerate(rings))]
    shape = unary_union(outer).buffer(gap, quad_segs=12)
    out = []
    for poly in getattr(shape, "geoms", [shape]):
        ring = poly.exterior
        n = max(int(ring.length / h), 8)
        pts = np.array([ring.interpolate(k * ring.length / n).coords[0] for k in range(n)])
        tan = np.roll(pts, -1, axis=0) - np.roll(pts, 1, axis=0)
        tan /= np.linalg.norm(tan, axis=1, keepdims=True)
        vel = np.array([field.vel(x, y) for x, y in pts])
        spd = np.linalg.norm(vel, axis=1)
        # normale vers le large : le point décalé sort du contour décalé
        nrm = np.stack([tan[:, 1], -tan[:, 0]], axis=1)
        probe = pts + WALL_PROBE * nrm
        flip = shapely.contains_xy(poly, probe[:, 0], probe[:, 1])
        probe[flip] = pts[flip] - WALL_PROBE * nrm[flip]
        outer = np.array([math.hypot(*field.vel(x, y)) for x, y in probe])
        ut = (vel * tan).sum(1)
        sign = np.where((np.abs(ut) >= WALL_ALIGN * spd) & (spd > 0.01), np.sign(ut), 0).astype(int)
        if (sign == sign[0]).all():                        # même sens tout autour (ou nulle part)
            seq = [(np.r_[np.arange(n), 0], sign[0])]
        else:                                              # tronçons de même sens ; le tour commence à une rupture
            start = int(np.nonzero(sign != np.roll(sign, 1))[0][0])
            order = (np.arange(n) + start) % n
            cuts = np.nonzero(np.diff(sign[order]))[0] + 1
            seq = [(idx, sign[idx[0]]) for idx in np.split(order, cuts)]
        for idx, sg in seq:
            if sg == 0 or len(idx) * h < WALL_MIN:
                continue
            idx = idx if sg > 0 else idx[::-1]
            inside = (pts[idx, 0] >= 0) & (pts[idx, 0] <= W) & (pts[idx, 1] >= 0) & (pts[idx, 1] <= H)
            if inside.all():
                out.append((pts[idx], outer[idx]))     # couleur : l'air qui longe la lettre, pas la couche ralentie
    return out


class EvenLines:
    """Lignes de courant à espacement variable (Jobard et Lefer, 1997, avec une densité locale).

    Une ligne part d'une graine et est intégrée dans les deux sens (RK4, pas d'abscisse curviligne
    constant) ; elle s'arrête au bord de l'image, contre une lettre, là où l'air est presque arrêté,
    ou dès qu'elle passe à moins de la moitié de l'espacement local d'une autre ligne (ou d'elle-même,
    dans un tourbillon). Graines : une couronne le long des lettres (les lignes épousent le contour),
    le bord d'entrée, puis de part et d'autre de chaque ligne acceptée, à l'espacement local."""

    def __init__(self, field: Field, dens: np.ndarray, h: float = 0.35, min_len: float = 24.0):
        self.f, self.D, self.h, self.min_len = field, dens, h, min_len
        self.cell = float(dens.min())
        self.grid: dict[tuple[int, int], list[tuple[float, float]]] = {}
        self.lines: list[tuple[np.ndarray, np.ndarray]] = []

    def d_at(self, x, y) -> float:
        i = min(max(int(y + PAD_Y), 0), self.D.shape[0] - 1)
        j = min(max(int(x + PAD_L), 0), self.D.shape[1] - 1)
        return self.D.item(i, j)

    def _key(self, x, y):
        return int(math.floor(x / self.cell)), int(math.floor(y / self.cell))

    def _near(self, x, y, d, grid) -> bool:
        gx, gy = self._key(x, y)
        r, d2, g = int(d / self.cell) + 1, d * d, grid.get
        for i in range(gx - r, gx + r + 1):
            for j in range(gy - r, gy + r + 1):
                for px, py in g((i, j), ()):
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
            dt = 0.5 * self.d_at(x, y)
            if self._near(x, y, dt, self.grid):
                break
            # boucle sur elle-même : points de la ligne vieux de plus de 3 espacements
            gx, gy = self._key(x, y)
            lim = 3 * 2 * dt
            r = int(dt / self.cell) + 1
            if any((px - x) ** 2 + (py - y) ** 2 < dt * dt and abs(ps - sign * s) > lim
                   for i in range(gx - r, gx + r + 1) for j in range(gy - r, gy + r + 1)
                   for px, py, ps in own.get((i, j), ())):
                break
            pts.append((x, y))
            own.setdefault((gx, gy), []).append((x, y, sign * s))
        return pts

    def trace(self, x, y) -> bool:
        if not (0 <= x <= W and 0 <= y <= H) or self.f.blocked(x, y) or self._near(x, y, 0.9 * self.d_at(x, y), self.grid):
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

    def add(self, p: np.ndarray, spd: np.ndarray) -> None:
        """Ligne imposée (couche de paroi) : enregistrée comme une ligne acceptée."""
        for px, py in p:
            self.grid.setdefault(self._key(px, py), []).append((float(px), float(py)))
        self.lines.append((p, spd))

    def _neighbours(self, p: np.ndarray, queue: list) -> None:
        """Graines de part et d'autre d'une ligne acceptée, à l'espacement local."""
        a = 0
        while a < len(p) - 1:
            d = self.d_at(*p[a])
            t = p[a + 1] - p[a]
            n = np.array([-t[1], t[0]]) / (math.hypot(*t) or 1)
            for sgn in (1, -1):
                c = p[a] + sgn * d * n
                queue.append((float(c[0]), float(c[1])))
            a += max(1, int(d / self.h))

    def run(self, wall: list[tuple[np.ndarray, np.ndarray]]) -> list[tuple[np.ndarray, np.ndarray]]:
        """Couche de paroi imposée, puis graines autour d'elle (les lignes s'éloignent des lettres), puis le bord d'entrée."""
        queue: list[tuple[float, float]] = []
        for p, sp in wall:
            self.add(p, sp)
        for p, _ in wall:
            self._neighbours(p, queue)
        y = self.d_at(1.0, 0.0) / 2
        while y < H:
            queue.append((1.0, y))
            y += self.d_at(1.0, y)
        k = 0
        while k < len(queue):
            if self.trace(*queue[k]):
                self._neighbours(self.lines[-1][0], queue)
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


# Dégradés : les lignes vont de gauche à droite, la couleur est une fonction de x (tranches de 4 unités).
# Deux lignes dont les niveaux de vitesse diffèrent de moins de `tol` sur toute leur étendue partagent
# le même dégradé (écart de 0,07 de niveau, soit un demi-palier de l'échelle : à peine visible sur un trait de 1 px).
XS = np.arange(0, W + 4, 4.0)


def profile(pts: np.ndarray, spd: np.ndarray, q: np.ndarray):
    """Niveau de vitesse (0 à 1) par tranche de x, prolongé hors de la ligne ; et bornes (indices de tranche)."""
    idx = np.clip(np.searchsorted(XS, pts[:, 0]), 0, len(XS) - 1)
    lv = np.full(len(XS), np.nan)
    for k in np.unique(idx):
        lv[k] = level(float(spd[idx == k].mean()), q)
    ok = ~np.isnan(lv)
    return np.interp(np.arange(len(XS)), np.nonzero(ok)[0], lv[ok]), (int(idx.min()), int(idx.max()))


def pool(profiles, tol: float):
    """Affecte chaque ligne au dégradé le plus proche (écart max < tol sur son étendue), sinon en crée un."""
    order = sorted(range(len(profiles)), key=lambda i: -(profiles[i][1][1] - profiles[i][1][0]))
    leaders: list[np.ndarray] = []
    assign = [0] * len(profiles)
    for i in order:
        lv, (a, b) = profiles[i]
        best, err = -1, tol
        for k, ref in enumerate(leaders):
            e = float(np.abs(ref[a:b + 1] - lv[a:b + 1]).max())
            if e < err:
                best, err = k, e
        if best < 0:
            leaders.append(lv)
            best = len(leaders) - 1
        assign[i] = best
    return leaders, assign


def stops_for(lv: np.ndarray, tol: float = 26.0):
    """Arrêts d'un dégradé horizontal : on ne garde que les arrêts nécessaires (écart de couleur < tol, sur 255)."""
    cols = np.stack([ramp(v) for v in lv])
    keep = [0]
    while keep[-1] < len(XS) - 1:
        i, j = keep[-1], keep[-1] + 1
        while j + 1 < len(XS):           # étend tant que l'interpolation linéaire reste fidèle
            t = (np.arange(i, j + 2) - i) / (j + 1 - i)
            approx = cols[i] + t[:, None] * (cols[j + 1] - cols[i])
            if np.abs(approx - cols[i:j + 2]).max() > tol:
                break
            j += 1
        keep.append(j)
    return [(XS[k] / W, "#%02x%02x%02x" % tuple(int(round(c)) for c in cols[k])) for k in keep]


# --------------------------------------------------------------------------- SVG

N_COMETS = 60        # lignes animées (une comète chacune) : les plus visibles, réparties par zone ; les autres restent fixes
SHORT, SHORT_MIN = 260.0, 60.0    # ligne courte (creux, tourbillons) : comète courte ; en dessous de 60 unités, pas de comète
PER_S, TAIL_S, HEAD_S = 160.0, 34.0, 6.0
STEP_FPS = 24        # les comètes avancent par pas de 1/24 s, toutes sur la même horloge : le navigateur ne redessine
                     # l'image que 24 fois par seconde au lieu de 60 (plus que la voiture, 15, et l'avion, 12)
ZONE_SHARE = {"haut": 0.3, "bas": 0.3, "sillage": 0.23, "creux": 0.17}   # 18, 18, 14 et 10 comètes sur 60
TAIL, HEAD = 70.0, 9.0
PER = 340.0          # motif le long d'une ligne animée : une comète tous les 340 unités, comme la bannière de main
FADE, FADE_TO = 60.0, 0.22   # atténuation des lignes sur les 60 dernières unités, jusqu'à 22 %
PACE = 75.0          # unités/s d'une comète dans l'air à U0 : sa vitesse suit celle de sa ligne


def num(v: float) -> str:
    t = f"{v:.1f}".rstrip("0").rstrip(".")
    t = t.replace("0.", ".", 1) if t.startswith(("0.", "-0.")) else t
    return t if t not in ("", "-") else "0"


def off(o: float) -> str:
    """Décalage d'un arrêt de dégradé, au millième, sans zéros inutiles (« .125 », « 0 », « 1 »)."""
    t = f"{o:.3f}".rstrip("0").rstrip(".")
    return t[1:] if t.startswith("0.") else (t or "0")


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


def build_svg(name_d, sub_d, lines, grads, alt) -> str:
    """lines : (tracé, indice du dégradé, comète : None ou (période, phase dans [0, 1), durée en s), paroi) ; grads : arrêts.

    Les lignes sans comète sont des tracés simples. Les lignes à comète (au plus N_COMETS) sont définies une
    fois dans <defs> et clonées en quatre couches (base, traîne, milieu, tête), décalées par stroke-dashoffset.
    Dans une <img>, le navigateur redessine toute l'image à chaque pas de l'animation : moins de couches animées
    et pas de masque, c'est d'autant moins de travail par image. Les comètes avancent par pas (steps), calées sur
    une horloge commune à STEP_FPS images par seconde : entre deux pas, rien ne change, rien n'est redessiné."""
    gdefs, paths, statics, groups = [], [], [], []
    for k, stops in enumerate(grads):
        st = "".join(f'<stop offset="{off(o)}" stop-color="{c}"/>' for o, c in stops)
        gdefs.append(f'<linearGradient id="g{k}" gradientUnits="userSpaceOnUse" x2="{W}">{st}</linearGradient>')
    n_anim = 0
    for d, k, comet, wall in lines:
        if comet is None:
            statics.append(f'<path class="b" d="{d}" stroke="url(#g{k})"/>')   # paroi comprise : même trait que l'air
            continue
        per, phase, dur = comet
        k_steps = max(1, round(dur * STEP_FPS))           # durée et retard calés sur une horloge commune à STEP_FPS
        dur = k_steps / STEP_FPS
        delay = round(-phase * dur * STEP_FPS) / STEP_FPS
        i = n_anim
        n_anim += 1
        paths.append(f'<path id="l{i}" d="{d}" stroke="url(#g{k})"/>')
        short = ' class="s"' if per == PER_S else ""
        groups.append(f'<g{short} style="stroke-dashoffset:{phase * per:.0f};--d:{delay:.6f}s;--t:{dur:.6f}s;--s:steps({k_steps})">'
                      f'<use href="#l{i}" class="b"/><use href="#l{i}" class="t"/>'
                      f'<use href="#l{i}" class="m"/><use href="#l{i}" class="h"/></g>')
    css = (
        # sur les <use> : le clone hérite de fill et stroke-* (une règle sur le <path> de <defs> ne l'atteint pas)
        "use,.b{fill:none;stroke-linecap:round;stroke-linejoin:round}"
        ".b{stroke-width:.7px;opacity:.45}"
        # motif d'une comète par période de PER unités : plus long que les lignes, une seule comète à la fois
        f".t{{stroke-width:1.1px;opacity:.35;stroke-dasharray:{TAIL:g} {PER - TAIL:g}}}"
        f".m{{stroke-width:1.5px;opacity:.65;stroke-dasharray:0 {TAIL / 2:g} {TAIL / 2:g} {PER - TAIL:g}}}"
        f".h{{stroke-width:2.4px;stroke-dasharray:0 {TAIL - HEAD:g} {HEAD:g} {PER - TAIL:g}}}"
        "@media (prefers-reduced-motion:no-preference){.t,.m,.h{animation-name:f;"
        "animation-duration:var(--t);animation-delay:var(--d);animation-timing-function:var(--s);"
        "animation-iteration-count:infinite}}"
        f"@keyframes f{{from{{stroke-dashoffset:{PER:g}}}to{{stroke-dashoffset:0}}}}"
        # lignes courtes (creux) : comète courte sur un motif court
        f".s>.t{{stroke-dasharray:{TAIL_S:g} {PER_S - TAIL_S:g}}}"
        f".s>.m{{stroke-dasharray:0 {TAIL_S / 2:g} {TAIL_S / 2:g} {PER_S - TAIL_S:g}}}"
        f".s>.h{{stroke-dasharray:0 {TAIL_S - HEAD_S:g} {HEAD_S:g} {PER_S - TAIL_S:g}}}"
        "@media (prefers-reduced-motion:no-preference){.s>*{animation-name:g}}"
        f"@keyframes g{{from{{stroke-dashoffset:{PER_S:g}}}to{{stroke-dashoffset:0}}}}"
    )
    fy = H - FADE
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'role="img" aria-labelledby="t">'
        f'<title id="t">{esc(alt)}</title>'
        f"<style>{css}</style>"
        f'<defs><linearGradient id="bg" x2="0" y2="1"><stop offset="0" stop-color="{BG_TOP}"/>'
        f'<stop offset="1" stop-color="{BG_BOTTOM}"/></linearGradient>'
        # bas de l'image : voile de la couleur du fond sur les lignes (elles tombent à 22 %), pour toucher
        # le haut sombre de la voiture sans couture ; un voile coûte bien moins qu'un masque à chaque image
        f'<linearGradient id="fg" gradientUnits="userSpaceOnUse" y1="{fy}" x2="0" y2="{H}">'
        f'<stop offset="0" stop-color="{mix_bg(fy / H)}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{BG_BOTTOM}" stop-opacity="{1 - FADE_TO:g}"/></linearGradient>'
        + "".join(gdefs) + "".join(paths) +
        "</defs>"
        f'<rect width="{W}" height="{H}" fill="url(#bg)"/>'
        + "".join(statics) + "".join(groups) +
        f'<rect y="{fy}" width="{W}" height="{FADE:g}" fill="url(#fg)"/>'
        f'<path d="{name_d}" fill="{INK}"/><path d="{sub_d}" fill="{SUB_INK}"/>'
        "</svg>"
    )


def mix_bg(t: float) -> str:
    """Couleur du fond (dégradé vertical) à la hauteur relative t."""
    a, b = hex_rgb(BG_TOP), hex_rgb(BG_BOTTOM)
    return "#%02x%02x%02x" % tuple(int(round(v)) for v in a + (b - a) * t)


NAME_END = 700.0     # bout du nom (fixé à la mise en forme)


def zone_of(p: np.ndarray, d_name_at) -> str:
    """Zone d'une ligne, pour répartir les comètes : creux (entre et contre les lettres), sillage, haut, bas."""
    cx, cy = float(p[:, 0].mean()), float(p[:, 1].mean())
    if float(np.mean(d_name_at(p) < 12)) > 0.5:
        return "creux"
    if cx > NAME_END:
        return "sillage"
    return "haut" if cy < NAME_BASE - 40 else "bas"


def pick_comets(lines_raw, profs, wall_n: int, n_max: int, near_text, d_name_at) -> list[int]:
    """Lignes qui portent une comète : les plus visibles, réparties dans toute l'image.

    Visibilité : longueur dans l'image × (0,4 + niveau de vitesse moyen : les lignes chaudes ressortent).
    Les candidates sont rangées par zone (haut, bas, sillage, creux) et prises à tour de rôle, la plus
    visible de chaque zone d'abord, jusqu'au quota de la zone (ZONE_SHARE) ; une ligne est écartée si la majorité de son tracé passe à moins de
    5 unités des lignes déjà prises (pas deux comètes côte à côte). Jamais sur une ligne de paroi (les
    `wall_n` premières), ni sur une ligne qui frôle le texte (`near_text`) : une comète ne passe pas
    sur une lettre."""
    zones: dict[str, list[tuple[float, int]]] = {}
    for i, ((p, _), (lv, (a, b))) in enumerate(zip(lines_raw, profs)):
        if i < wall_n or near_text(p) > 0.05:
            continue
        length = float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
        if length < SHORT_MIN:
            continue
        zones.setdefault(zone_of(p, d_name_at), []).append((length * (0.4 + float(lv[a:b + 1].mean())), i))
    for z in zones.values():
        z.sort(reverse=True)
    taken, cells = [], set()
    order = sorted(zones)                                  # ordre fixe : déterministe
    quota = {z: round(n_max * ZONE_SHARE.get(z, 0)) for z in order}
    while len(taken) < n_max and any(zones[z] and quota[z] for z in order):
        for z in order:
            while zones[z] and quota[z]:
                _, i = zones[z].pop(0)
                pts = lines_raw[i][0][::12]
                keys = {(int(x // 5), int(y // 5)) for x, y in pts}
                near = sum(k in cells for k in keys)              # cases de 5 unités déjà occupées par une comète
                if near > 0.5 * len(keys):
                    continue
                taken.append(i)
                cells |= keys
                quota[z] -= 1
                break
            if len(taken) >= n_max:
                break
    return sorted(taken)


def speed_knots(lines_raw) -> np.ndarray:
    """Nœuds de vitesse de l'échelle, recalés sur les lignes : quantiles de la vitesse le long des tracés,
    pondérés par la longueur, aux parts LEVEL_SHARE. Même répartition des couleurs que la bannière de main."""
    sp = np.concatenate([s[:-1] for _, s in lines_raw])
    w = np.concatenate([np.linalg.norm(np.diff(p, axis=0), axis=1) for p, _ in lines_raw])
    o = np.argsort(sp)
    cum = np.cumsum(w[o]) / w.sum()
    q = np.interp(LEVEL_SHARE, cum, sp[o])
    return np.maximum.accumulate(q + np.arange(len(q)) * 1e-6)


def compose(lines_raw, wall_n, name_d, sub_d, tol: float, eps: float, alt_fmt: str, n_comets: int, near_text, d_name_at):
    """Lignes brutes → SVG : simplification, couleurs, dégradés mutualisés, comètes.
    Retourne (svg, nb de dégradés, nb de comètes, nœuds de vitesse)."""
    rng = np.random.default_rng(1952)
    q = speed_knots(lines_raw)
    profs = [profile(p, sp, q) for p, sp in lines_raw]
    comets = set(pick_comets(lines_raw, profs, wall_n, n_comets, near_text, d_name_at))
    leaders, assign = pool(profs, tol)
    grads = [stops_for(lv) for lv in leaders]
    lines = []
    for i, (p, sp) in enumerate(lines_raw):
        k = rdp(p, eps if i >= wall_n else eps / 2)          # contour des lettres : simplifié plus finement
        ph = float(rng.random())
        comet = None
        if i in comets:
            length = float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
            per = PER if length >= SHORT else PER_S          # ligne courte (creux) : comète courte, motif court
            comet = (per, ph, per / (PACE * max(float(sp.mean()), 0.08)))
        lines.append((rel_path(p[k]), assign[i], comet, i < wall_n))
    svg = build_svg(name_d, sub_d, lines, grads, alt_fmt.format(n=len(lines)))
    return svg, len(grads), len(comets), q


# --------------------------------------------------------------------------- principal

def main() -> None:
    global CELL
    ap = argparse.ArgumentParser()
    ap.add_argument("--cell", type=int, default=int(CELL), help="mailles par unité du viewBox")
    ap.add_argument("--traversals", type=float, default=TRAVERSALS)
    ap.add_argument("--steps", type=int, default=0, help="nombre de pas (0 : déduit de --traversals)")
    ap.add_argument("--avg-from", type=float, default=AVG_FROM, help="début de la moyenne temporelle (traversées)")
    ap.add_argument("--instant", action="store_true", help="lignes du champ du dernier pas, pas du champ moyen")
    ap.add_argument("--wall-gap", type=float, default=WALL_GAP, help="écart de la première ligne au contour des lettres (unités)")
    ap.add_argument("--comets", type=int, default=N_COMETS, help="nombre maximal de lignes animées")
    ap.add_argument("--dens", type=float, default=DENS, help="facteur d'espacement des lignes (relevé si le SVG dépasse --limit)")
    ap.add_argument("--tol", type=float, default=0.07, help="écart de niveau toléré entre lignes partageant un dégradé")
    ap.add_argument("--eps", type=float, default=0.16, help="simplification des tracés (unités)")
    ap.add_argument("--limit", type=int, default=LIMIT, help="poids maximal du SVG (octets)")
    ap.add_argument("--fit", type=int, default=12, help="essais d'ajustement de l'espacement au poids maximal")
    ap.add_argument("--out", type=Path, default=ASSETS / "banner.svg")
    ap.add_argument("--info", type=Path, default=ROOT / "data" / "banner.json")
    ap.add_argument("--field", type=Path, help="champ (.npz) : relu s'il existe, sinon écrit après le calcul")
    ap.add_argument("--solve-only", action="store_true", help="calcule le champ et s'arrête (mesure de vitesse)")
    args = ap.parse_args()
    CELL = float(args.cell)

    global NAME_END
    name_d, name_polys, name_w = shape_text(NAME, NAME_FONT, NAME_SIZE, X0, NAME_BASE, NAME_TRACK)
    NAME_END = X0 + name_w
    sub_d, sub_polys, sub_w = shape_text(SUB, SUB_FONT, SUB_SIZE, X0 + 2, SUB_BASE)
    nx, ny = int((W + PAD_L + PAD_R) * CELL), int((H + 2 * PAD_Y) * CELL)
    t0 = time.perf_counter()
    solid, d_name, d_sub = build_masks(name_polys, sub_polys, nx, ny)
    print(f"masques : {nx} × {ny} mailles, {time.perf_counter() - t0:.0f} s", flush=True)
    cap = NAME_SIZE * 0.698          # hauteur des capitales de Plex Sans (698/1000)
    steps = args.steps or int(args.traversals * nx / U0)

    avg_from = int(args.avg_from * nx / U0)
    if args.field and args.field.exists():
        z = np.load(args.field)
        ux, uy, tau, secs = z["ux"], z["uy"], float(z["tau"]), float(z["secs"])
        steps = int(z["steps"]) if "steps" in z else steps
        mean = {"ux": z["mx"], "uy": z["my"], "samples": int(z["samples"]), "avg_from": int(z["avg_from"])} if "mx" in z else {}
        print(f"champ relu : {args.field.name}" + (f" (moyenne de {mean['samples']} instants)" if mean else " (instant seul)"), flush=True)
    else:
        print(f"Calcul : {nx} × {ny} mailles ({nx * ny / 1e6:.2f} M), {steps} pas, Re {RE}, U0 {U0}, "
              f"moyenne à partir du pas {avg_from}", flush=True)
        ux, uy, tau, secs, mean = solve(solid, cap, steps, avg_from)
        print(f"calcul : {secs:.0f} s, {nx * ny * steps / secs / 1e6:.0f} millions de mailles par seconde, τ = {tau:.3f}, "
              f"{mean.get('samples', 0)} instants moyennés", flush=True)
        if args.field:
            # instant et moyenne, en float32, avec de quoi refaire le rendu sans recalculer (champ_run)
            extra = ({"mx": mean["ux"].astype(np.float32), "my": mean["uy"].astype(np.float32),
                      "samples": mean["samples"], "avg_from": mean["avg_from"]} if mean else {})
            np.savez_compressed(args.field, ux=ux.astype(np.float32), uy=uy.astype(np.float32), tau=tau, secs=secs,
                                steps=steps, cell=CELL, margin=MARGIN, **extra)
    if args.solve_only:
        return

    keep = solid | (d_sub <= SUB_KEEP)    # où les lignes n'entrent pas (le calcul, lui, a utilisé `solid`)
    use_mean = bool(mean) and not args.instant
    field = Field(mean["ux"] if use_mean else ux, mean["uy"] if use_mean else uy, keep)
    wk = disturbance(field)
    wall = wall_lines(name_polys, field, args.wall_gap)
    def at(arr, p: np.ndarray) -> np.ndarray:
        cx, cy = to_cells(p[:, 0], p[:, 1])
        return arr[np.clip(cy.astype(int), 0, arr.shape[0] - 1), np.clip(cx.astype(int), 0, arr.shape[1] - 1)]

    def near_text(p: np.ndarray) -> float:
        """Part du tracé à moins de 2,5 unités du nom (la ligne de paroi est à 0,9) ou de 6 unités du sous-titre."""
        return float(((at(d_name, p) < 2.5) | (at(d_sub, p) < 6)).mean())

    d_name_at = lambda p: at(d_name, p)
    print(f"paroi : {len(wall)} tronçons sur le contour des lettres, {sum(len(p) for p, _ in wall) * 0.35:.0f} unités", flush=True)
    alt_fmt = ("Wilson Sevou, simulation numérique — mécanique des fluides — thermique. Le nom est un obstacle dans un écoulement d'air calculé "
               f"(Boltzmann sur réseau, Reynolds {RE}, {int(CELL)} mailles par unité) : {{n}} lignes de courant, colorées du bleu (air lent) au rouge "
               "(air rapide), épousent le contour des lettres, tourbillonnent dans leurs creux et s'étirent en sillage.")

    # L'espacement des lignes est ajusté pour que le SVG tienne sous la limite (plus de lignes = plus de poids) :
    # recherche par encadrement, le poids décroît avec l'espacement.
    best, scale, too_big, fits = None, args.dens, None, None
    for it in range(args.fit):
        t1 = time.perf_counter()
        raw = EvenLines(field, density_map(wk, d_name, d_sub, scale, X0 + 2 + sub_w)).run(wall)
        svg, ng, nc, q = compose(raw, len(wall), name_d, sub_d, args.tol, args.eps, alt_fmt, args.comets, near_text, d_name_at)
        size = len(svg.encode())
        print(f"essai {it + 1} : espacement ×{scale:.2f}, {len(raw)} lignes, {nc} comètes, {ng} dégradés, {size / 1000:.1f} Ko, "
              f"{time.perf_counter() - t1:.0f} s", flush=True)
        if size <= args.limit:
            fits = scale
            if best is None or size > best[0]:
                best = (size, svg, len(raw), ng, scale, nc, q)
        else:
            too_big = scale
        if size <= args.limit:            # champ moyen : on ne remplit pas jusqu'à la limite, l'espacement reste celui choisi
            break
        if too_big is not None and fits is not None:
            scale = math.sqrt(too_big * fits)
        else:
            scale *= max(0.5, min(2.0, (size / (0.97 * args.limit)) ** 1.5))
    if best is None:
        raise SystemExit(f"impossible de tenir sous {args.limit} octets en {args.fit} essais")
    size, svg, n_lines, n_grads, scale, n_comets, q = best
    args.out.write_text(svg, encoding="utf-8")

    alt = alt_fmt.format(n=n_lines)
    info = {
        "date": datetime.now(TZ).date().isoformat(),
        "grid": [nx, ny], "cells_per_unit": CELL, "steps": steps, "u0": U0, "re": RE,
        "re_length": "hauteur des capitales", "tau": round(tau, 4), "seconds": round(secs, 1),
        "lines": n_lines, "wall_segments": len(wall), "wall_gap": args.wall_gap, "comets": n_comets,
        "field": "moyenne temporelle" if use_mean else "instant",
        **({"avg_samples": mean["samples"], "avg_from_step": mean["avg_from"]} if use_mean else {}),
        "gradients": n_grads, "line_spacing_factor": round(scale, 3),
        "speed_knots_over_u0": [round(float(v), 3) for v in q], "level_share": LEVEL_SHARE,
        "svg_bytes": size, "alt": alt,
    }
    args.info.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{args.out.name} : {size / 1000:.1f} Ko, {n_lines} lignes, {n_grads} dégradés, calcul {secs:.0f} s, τ = {tau:.3f}")


if __name__ == "__main__":
    main()
