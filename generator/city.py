"""Feuille 06 · la ville : un bâtiment par semaine sur les 12 derniers mois.

Lit data/github.json (clé calendar_weeks : contributions par semaine du calendrier
public) et écrit assets/city-{light,dark}.svg.

Dessin isométrique (losanges 2:1) en SVG pur, sans foreignObject ni animation :
- les semaines sont alignées de gauche à droite, en quinconce sur deux rangs ;
- la hauteur d'un bâtiment est proportionnelle aux contributions de la semaine ;
  une semaine sans contribution est une parcelle réservée : empreinte de fondation
  en pointillés, en retrait du losange, avec un repère d'axe au centre (plan coté) ;
- jour : toits en `sun`, ombres longues portées vers la gauche (aplat d'encre léger) ;
- nuit : volumes sombres, fenêtres allumées en `star` (positions fixes, graine),
  étoiles dans le ciel, horizon en `sun`.

Usage : python generator/city.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, MONTHS_FR, PALETTE, ROOT, esc, fonts_for, sheet_no  # noqa: E402

DATA = ROOT / "data" / "github.json"
W, H = 840, 360
X0, X1 = 42, 798           # zone utile
GROUND = 300               # ligne de sol du rang avant (horizon)
MAX_H = 150                # hauteur du plus haut bâtiment
FOOT = 0.80                # empreinte d'une parcelle vide, en proportion du losange
SHADOW = 1.2               # longueur de l'ombre = hauteur × SHADOW (jour), vers la gauche :
                           # le soleil de la bannière se lève à droite


def lots(n: int) -> list[tuple[float, float, float]]:
    """(cx, y du sol, demi-largeur) de chaque semaine, en quinconce sur deux rangs."""
    step = (X1 - X0) / (n + 1)          # pas horizontal entre deux semaines
    hw = step * 0.92                    # demi-largeur du losange (les voisins se touchent presque)
    out = []
    for i in range(n):
        back = i % 2 == 0
        out.append((X0 + step * (i + 1), GROUND - (hw / 2 if back else 0), hw))
    return out


def box(cx: float, gy: float, hw: float, h: float) -> dict[str, str]:
    """Polygones d'un parallélépipède isométrique posé sur le losange (cx, gy)."""
    hh = hw / 2
    left, right, bottom, top = (cx - hw, gy), (cx + hw, gy), (cx, gy + hh), (cx, gy - hh)

    def pts(*ps: tuple[float, float]) -> str:
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in ps)

    up = lambda p: (p[0], p[1] - h)  # noqa: E731
    return {
        "left": pts(left, bottom, up(bottom), up(left)),
        "right": pts(bottom, right, up(right), up(bottom)),
        "roof": pts(up(left), up(top), up(right), up(bottom)),
        "lot": pts(left, top, right, bottom),
        "footprint": pts(*[(cx + (x - cx) * FOOT, gy + (y - gy) * FOOT)
                           for x, y in (left, top, right, bottom)]),
        "shadow": pts(top, left, bottom, (bottom[0] - h * SHADOW, bottom[1] - h * SHADOW * 0.06),
                      (left[0] - h * SHADOW, left[1] - h * SHADOW * 0.06),
                      (top[0] - h * SHADOW, top[1] - h * SHADOW * 0.06)),
    }


def windows(cx: float, gy: float, hw: float, h: float, seed: int) -> list[tuple[float, float]]:
    """Fenêtres allumées sur la face droite (nuit). Positions reproductibles."""
    rng = random.Random(seed)
    out = []
    hh = hw / 2
    floors = int((h - 6) // 7)
    for f in range(floors):
        for c in (0.3, 0.7):
            if rng.random() < 0.45:
                x = cx + hw * c
                y = gy + hh * (1 - c) - 6 - f * 7
                out.append((x, y))
    return out


def stars(seed: int = 6) -> list[tuple[float, float, float]]:
    rng = random.Random(seed)
    out = []
    while len(out) < 40:
        x, y = rng.uniform(X0, X1), rng.uniform(140, 200)
        out.append((x, y, rng.uniform(0.9, 1.6)))
    return out


def render(data: dict, mode: str) -> str:
    c = PALETTE[mode]
    night = mode == "dark"
    weeks = data["calendar_weeks"]
    total = sum(w["count"] for w in weeks)
    peak = max((w["count"] for w in weeks), default=0) or 1
    pos = lots(len(weeks))

    cart = f"WILSUNRISE / {sheet_no('city')}"
    meta = f"{len(weeks)} SEMAINES · {total} CONTRIBUTIONS"
    title = "La ville"
    sub = "Un bâtiment par semaine, haut comme mes contributions. En pointillés, les semaines vides."

    s: list[str] = []
    # ciel de nuit : étoiles au-dessus des bâtiments, hors du texte
    if night:
        for x, y, r in stars():
            s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}" fill="{c["star"]}" opacity=".7"/>')

    # parcelles et ombres (sous les volumes)
    items = []
    for i, (w, (cx, gy, hw)) in enumerate(zip(weeks, pos)):
        h = 0 if not w["count"] else max(4, MAX_H * w["count"] / peak)
        items.append((i, w, cx, gy, hw, h))
    # parcelles vides : empreinte en pointillés + repère d'axe ; trait `muted` atténué,
    # plus présent que `line` (trop pâle la nuit) mais en retrait des bâtiments
    foot = c["muted"]
    for i, w, cx, gy, hw, h in items:
        b = box(cx, gy, hw, h)
        if h:
            s.append(f'<polygon points="{b["lot"]}" fill="none" stroke="{c["line"]}" stroke-width="1"/>')
            continue
        a = 1.5  # repère d'axe : petite croix au centre de la parcelle
        s.append(f'<g stroke="{foot}" stroke-width="1" fill="none" opacity=".8">'
                 f'<polygon points="{b["footprint"]}" stroke-dasharray="3 2" stroke-linejoin="round"/>'
                 f'<path d="M{cx - a:.1f} {gy:.1f}H{cx + a:.1f}M{cx:.1f} {gy - a:.1f}V{gy + a:.1f}"/></g>')
    if not night:
        for i, w, cx, gy, hw, h in items:
            if h:
                s.append(f'<polygon points="{box(cx, gy, hw, h)["shadow"]}" fill="{c["ink"]}" opacity=".12"/>')

    # volumes, de l'arrière vers l'avant (rang arrière d'abord), puis de gauche à droite
    face_l = c["bg"] if not night else "#121A33"
    face_r = c["line"] if not night else "#0E1528"
    stroke = c["ink"] if not night else c["muted"]
    for i, w, cx, gy, hw, h in sorted(items, key=lambda it: (it[3], it[2])):
        if not h:
            continue
        b = box(cx, gy, hw, h)
        s.append(f'<polygon points="{b["left"]}" fill="{face_l}" stroke="{stroke}" stroke-width="1" stroke-linejoin="round"/>')
        s.append(f'<polygon points="{b["right"]}" fill="{face_r}" stroke="{stroke}" stroke-width="1" stroke-linejoin="round"/>')
        s.append(f'<polygon points="{b["roof"]}" fill="{c["sun"]}" stroke="{stroke}" stroke-width="1" stroke-linejoin="round"/>')
        if night:
            for x, y in windows(cx, gy, hw, h, seed=i):
                s.append(f'<rect x="{x - 1.2:.1f}" y="{y - 1.6:.1f}" width="2.4" height="3.2" fill="{c["star"]}"/>')

    # horizon devant la ville
    horizon = c["ink"] if not night else c["sun"]
    s.append(f'<line x1="0" y1="{GROUND + 14}" x2="{W}" y2="{GROUND + 14}" stroke="{horizon}" stroke-width="1.5"/>')

    # cote du plus haut bâtiment (une seule par image, sous l'horizon)
    best = max(items, key=lambda it: it[5])
    labels_txt = ""
    cote_l = cote_r = 0.0
    if best[5]:
        bx = best[2]
        txt = f"{best[1]['count']} · sem. du {date.fromisoformat(best[1]['start']):%d.%m}"
        anchor = "end" if bx > W - 160 else "start"
        tx = bx + (6 if anchor == "start" else -6)
        s.append(f'<line x1="{bx:.1f}" y1="{GROUND + 18}" x2="{bx:.1f}" y2="{GROUND + 28}" stroke="{c["muted"]}" stroke-width="1"/>')
        s.append(f'<text x="{tx:.1f}" y="{GROUND + 32}" text-anchor="{anchor}" class="mono" fill="{c["ink"]}">{esc(txt)}</text>')
        tw = len(txt) * 16 * 0.6
        cote_l, cote_r = (tx - tw, tx) if anchor == "end" else (tx, tx + tw)
        labels_txt += txt

    # mois sous l'horizon (premier lot de chaque mois), sans chevaucher la cote
    last = -1e9
    for i, w in enumerate(weeks):
        d = date.fromisoformat(w["start"])
        if i and date.fromisoformat(weeks[i - 1]["start"]).month == d.month:
            continue
        x = pos[i][0]
        if x - last < 58 or x > X1 - 30 or (best[5] and cote_l - 50 < x < cote_r + 8):
            continue
        lab = MONTHS_FR[d.month - 1]
        s.append(f'<text x="{x:.1f}" y="{GROUND + 32}" class="mono" fill="{c["muted"]}">{lab}</text>')
        labels_txt += lab
        last = x

    head = (f'<text x="{X0}" y="41" class="cart" fill="{c["sun_text"]}">{cart}</text>'
            f'<text x="{X1}" y="41" class="annot" text-anchor="end" fill="{c["muted"]}">{esc(meta)}</text>'
            f'<text x="{X0}" y="86" class="h1" fill="{c["ink"]}">{esc(title)}</text>'
            f'<text x="{X0}" y="116" class="sub" fill="{c["muted"]}">{esc(sub)}</text>')

    fonts = fonts_for(sans_sb=title, sans=sub, mono=cart + meta + labels_txt)
    css = (fonts + ".mono{font:16px 'Plex Mono',ui-monospace,monospace}"
           ".annot{font:13px 'Plex Mono',ui-monospace,monospace}"
           ".cart{font:13px 'Plex Mono',ui-monospace,monospace;letter-spacing:1.5px}"
           ".h1{font:600 32px 'Plex Sans SB',system-ui,sans-serif;letter-spacing:-.3px}"
           ".sub{font:18px 'Plex Sans',system-ui,sans-serif}")
    active = sum(1 for w in weeks if w["count"])
    alt = (f"La ville : un bâtiment par semaine sur {len(weeks)} semaines, {total} contributions, "
           f"{active} semaines actives ; les {len(weeks) - active} autres sont des parcelles vides en pointillés. Semaine la plus haute : {best[1]['count']} contributions, "
           f"semaine du {date.fromisoformat(best[1]['start']):%d.%m.%Y}.")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-labelledby="t">\n<title id="t">{esc(alt)}</title>\n<style>{css}</style>\n'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="{c["bg"]}" stroke="{c["line"]}"/>\n'
            + head + "\n" + "\n".join(s) + "\n</svg>\n")


def main() -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    for mode in PALETTE:
        path = ASSETS / f"city-{mode}.svg"
        path.write_text(render(data, mode), encoding="utf-8")
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.1f} Ko")


if __name__ == "__main__":
    main()
