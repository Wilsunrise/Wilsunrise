"""Feuille « plan mécanique vivant » (prototype) : un bras robot en vue éclatée qui s'assemble.

Écrit assets/scene-{light,dark}.svg, 840×320, animé en CSS @keyframes seulement
(ni JavaScript ni SMIL), pour un affichage en <img> sur GitHub.

Boucle de 10 s :
  0,0 – 0,6 s  vue éclatée, pièces écartées le long de leurs lignes d'axe
  0,6 – 3,0 s  les pièces glissent et s'assemblent, de l'épaule vers la pince
  3,2 – 3,8 s  repères de nomenclature et cote apparaissent
  4,4 – 4,8 s  la pince se ferme ; 7,2 – 7,6 s elle se rouvre
  8,2 – 8,6 s  repères et cote s'effacent
  8,6 – 9,6 s  les pièces repartent en vue éclatée
Jour : plan à l'encre sur papier. Nuit : blueprint lumineux (double trait, sans filtre).
prefers-reduced-motion : état assemblé figé, repères visibles (styles par défaut).

Usage : python generator/scene.py
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, PALETTE, ROOT, esc, fonts_for  # noqa: E402

W, H = 840, 360
LOOP = 10.0
GROUND = 280

# Articulations (état assemblé)
SH = (170.0, 228.0)   # épaule
EL = (320.0, 150.0)   # coude
WR = (460.0, 170.0)   # poignet
TIP = (512.0, 170.0)  # bout de pince


def unit(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    return dx / n, dy / n


def add(*vs: tuple[float, float]) -> tuple[float, float]:
    return sum(v[0] for v in vs), sum(v[1] for v in vs)


def mul(k: float, v: tuple[float, float]) -> tuple[float, float]:
    return k * v[0], k * v[1]


D_UP, D_ARM, D_FORE = (0.0, -1.0), unit(SH, EL), unit(EL, WR)

# Décalage de chaque pièce en vue éclatée : cumulé le long de la chaîne cinématique.
OFF = {}
OFF["moteur"] = mul(30, D_UP)
OFF["bras"] = add(OFF["moteur"], mul(40, D_ARM))
OFF["coude"] = add(OFF["moteur"], mul(85, D_ARM))
OFF["avant"] = add(OFF["coude"], mul(50, D_FORE))
OFF["pince"] = add(OFF["coude"], mul(110, D_FORE), (30.0, 0.0))

# Entrée de chaque pièce (s) : de l'épaule vers la pince.
T_IN = {"moteur": 0.6, "bras": 0.9, "coude": 1.2, "avant": 1.5, "pince": 1.8}
SLIDE = 1.2

PARTS = [  # (repère, clé, nom, ancre assemblée, position de la bulle)
    (1, "socle", "Socle", (150.0, 266.0), (78.0, 256.0)),
    (2, "moteur", "Moteur d'épaule", (148.0, 220.0), (84.0, 190.0)),
    (3, "bras", "Bras", (245.0, 189.0), (206.0, 116.0)),
    (4, "coude", "Coude", (320.0, 127.0), (320.0, 72.0)),
    (5, "avant", "Avant-bras", (390.0, 160.0), (420.0, 104.0)),
    (6, "pince", "Pince", (500.0, 162.0), (556.0, 120.0)),
]


def pct(t: float) -> str:
    return f"{100 * t / LOOP:.2f}%"


def keyframes() -> str:
    ease = "animation-timing-function:cubic-bezier(.25,.8,.3,1)"
    out = []
    for key, (dx, dy) in OFF.items():
        t0 = T_IN[key]
        far, home = f"transform:translate({dx:.1f}px,{dy:.1f}px)", "transform:translate(0,0)"
        out.append(
            f"@keyframes k-{key}{{0%,{pct(t0)}{{{far};{ease}}}"
            f"{pct(t0 + SLIDE)},{pct(8.6)}{{{home};{ease}}}{pct(9.6)},100%{{{far}}}}}"
            f".p-{key}{{animation:k-{key} {LOOP:g}s infinite}}"
        )
    # repères et cote
    out.append(f"@keyframes k-note{{0%,{pct(3.2)}{{opacity:0}}{pct(3.8)},{pct(8.2)}{{opacity:1}}"
               f"{pct(8.6)},100%{{opacity:0}}}}.note{{animation:k-note {LOOP:g}s infinite}}")
    # mors de la pince : fermeture pendant la pause
    for cls, s in (("jaw-a", 1), ("jaw-b", -1)):
        out.append(f"@keyframes k-{cls}{{0%,{pct(4.4)}{{transform:translateY(0)}}"
                   f"{pct(4.8)},{pct(7.2)}{{transform:translateY({s * 5}px)}}{pct(7.6)},100%{{transform:translateY(0)}}}}"
                   f".{cls}{{animation:k-{cls} {LOOP:g}s infinite}}")
    return "@media (prefers-reduced-motion:no-preference){" + "".join(out) + "}"


def link(a: tuple[float, float], b: tuple[float, float], width: float, cls: str) -> str:
    """Bielle : capsule de a à b, avec deux trous d'axe."""
    ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    ln, r = math.hypot(b[0] - a[0], b[1] - a[1]), width / 2
    return (f'<g transform="translate({a[0]:.1f},{a[1]:.1f}) rotate({ang:.2f})">'
            f'<rect x="{-r:.1f}" y="{-r:.1f}" width="{ln + width:.1f}" height="{width:.1f}" rx="{r:.1f}" class="{cls}"/>'
            f'<line x1="{r + 6:.1f}" y1="0" x2="{ln - r - 6:.1f}" y2="0" class="ctr"/>'
            f'<circle cx="0" cy="0" r="{r * 0.36:.1f}" class="hole"/>'
            f'<circle cx="{ln:.1f}" cy="0" r="{r * 0.36:.1f}" class="hole"/></g>')


def parts() -> dict[str, str]:
    p = {}
    # 1 · socle : trapèze en coupe (hachures)
    x, y = SH[0], GROUND
    p["socle"] = (f'<path d="M{x - 62} {y}L{x - 46} {y - 30}H{x + 46}L{x + 62} {y}Z" class="solid cut"/>'
                  f'<path d="M{x - 40} {y - 30}V{y}M{x + 40} {y - 30}V{y}" class="thin"/>')
    # 2 · moteur d'épaule : carter + rotor
    p["moteur"] = (f'<rect x="{x - 34}" y="{SH[1] - 22}" width="68" height="44" rx="4" class="solid"/>'
                   + "".join(f'<line x1="{x - 28 + 8 * i}" y1="{SH[1] - 22}" x2="{x - 28 + 8 * i}" y2="{SH[1] - 14}" class="thin"/>'
                             for i in range(8))
                   + f'<circle cx="{x}" cy="{SH[1]}" r="17" class="solid"/>'
                     f'<circle cx="{x}" cy="{SH[1]}" r="6" class="hole"/>')
    # 3 · bras
    p["bras"] = link(SH, EL, 30, "solid")
    # 4 · coude : moteur de coude, vu de face
    p["coude"] = (f'<circle cx="{EL[0]}" cy="{EL[1]}" r="23" class="solid"/>'
                  f'<circle cx="{EL[0]}" cy="{EL[1]}" r="14" class="thin"/>'
                  + "".join(f'<line x1="{EL[0] + 14 * math.cos(a):.1f}" y1="{EL[1] + 14 * math.sin(a):.1f}" '
                            f'x2="{EL[0] + 19 * math.cos(a):.1f}" y2="{EL[1] + 19 * math.sin(a):.1f}" class="thin"/>'
                            for a in (k * math.pi / 6 for k in range(12)))
                  + f'<circle cx="{EL[0]}" cy="{EL[1]}" r="5" class="hole"/>')
    # 5 · avant-bras
    p["avant"] = link(EL, WR, 22, "solid")
    # 6 · pince : poignet + deux mors
    wx, wy = WR
    p["pince"] = (f'<rect x="{wx - 6}" y="{wy - 15}" width="22" height="30" rx="3" class="solid"/>'
                  f'<g class="jaw-a"><path d="M{wx + 16} {wy - 13}H{TIP[0]}V{wy - 5}H{wx + 30}Z" class="solid"/></g>'
                  f'<g class="jaw-b"><path d="M{wx + 16} {wy + 13}H{TIP[0]}V{wy + 5}H{wx + 30}Z" class="solid"/></g>')
    return p


def axes() -> str:
    """Lignes d'axe (trait mixte) le long desquelles glissent les pièces."""
    ext = lambda a, d, k: (a[0] + d[0] * k, a[1] + d[1] * k)  # noqa: E731
    segs = [
        (SH, ext(SH, D_UP, -60), ext(SH, D_UP, 62)),
        (SH, ext(SH, D_ARM, -26), ext(EL, D_ARM, 130)),
        (EL, ext(EL, D_FORE, -30), ext(TIP, D_FORE, 250)),
    ]
    return "".join(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" class="axis"/>'
                   for _, a, b in segs)


def render(mode: str) -> str:
    c = PALETTE[mode]
    night = mode == "dark"
    stroke = c["sky"] if night else c["ink"]
    cart = "WILSUNRISE / 02"  # prototype : la scène suit la bannière
    meta = "BRAS ROBOT · VUE ÉCLATÉE · ÉCH. 1:5"
    reach = TIP[0] - SH[0]
    cote = f"portée {reach:.0f}"
    bom_title = "NOMENCLATURE"

    css = (
        f".solid{{fill:{c['bg']};stroke:{stroke};stroke-width:1.5;stroke-linejoin:round}}"
        f".cut{{fill:url(#hatch)}}"
        f".thin{{fill:none;stroke:{stroke};stroke-width:1;opacity:.7}}"
        f".hole{{fill:{c['bg']};stroke:{stroke};stroke-width:1}}"
        f".ctr{{stroke:{c['muted']};stroke-width:.8;stroke-dasharray:10 3 2 3}}"
        f".axis{{stroke:{c['muted'] if night else c['line']};stroke-width:1;stroke-dasharray:14 4 2 4;opacity:{.55 if night else 1}}}"
        f".lead{{stroke:{c['muted']};stroke-width:1;fill:none}}"
        f".ball{{fill:{c['bg']};stroke:{c['sun']};stroke-width:1.5}}"
        f".num{{font:16px 'Plex Mono',ui-monospace,monospace;fill:{c['sun_text']};text-anchor:middle}}"
        f".mono{{font:16px 'Plex Mono',ui-monospace,monospace;fill:{c['ink']}}}"
        f".muted{{fill:{c['muted']}}}"
        f".cart{{font:13px 'Plex Mono',ui-monospace,monospace;letter-spacing:1.5px;fill:{c['sun_text']}}}"
        f".annot{{font:13px 'Plex Mono',ui-monospace,monospace;letter-spacing:1.5px;fill:{c['muted']}}}"
        f".dim{{stroke:{c['muted']};stroke-width:1;fill:none}}"
    )
    if night:  # blueprint : un halo large et pâle sous chaque trait, sans filtre
        css += (f".glow .solid,.glow .hole{{fill:none;stroke:{c['sky']};stroke-width:6;opacity:.14}}"
                f".glow .thin,.glow .cut{{display:none}}")

    pieces = parts()
    body: list[str] = [axes()]
    for _, key, *_ in PARTS:
        g = pieces[key]
        glow = f'<g class="glow">{g}</g>' if night else ""
        cls = f' class="p-{key}"' if key in OFF else ""
        body.append(f"<g{cls}>{glow}{g}</g>")

    # horizon / sol
    horizon = c["sun"] if night else c["ink"]
    body.append(f'<line x1="0" y1="{GROUND}" x2="{W}" y2="{GROUND}" stroke="{horizon}" stroke-width="1.5"/>')

    # repères, cote (apparaissent une fois la pièce assemblée)
    note: list[str] = []
    for n, _key, _name, (ax, ay), (bx, by) in PARTS:
        d = math.hypot(ax - bx, ay - by)
        sx, sy = bx + (ax - bx) * 12 / d, by + (ay - by) * 12 / d
        note.append(f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ax:.1f}" y2="{ay:.1f}" class="lead"/>'
                    f'<circle cx="{ax:.1f}" cy="{ay:.1f}" r="1.8" fill="{c["muted"]}"/>'
                    f'<circle cx="{bx}" cy="{by}" r="12" class="ball"/>'
                    f'<text x="{bx}" y="{by + 5.5}" class="num">{n}</text>')
    y = GROUND + 22
    note.append(f'<path d="M{SH[0]} {GROUND + 6}V{y + 6}M{TIP[0]} {GROUND + 6}V{y + 6}M{SH[0]} {y}H{TIP[0]}'
                f'M{SH[0] + 8} {y - 4}L{SH[0]} {y}L{SH[0] + 8} {y + 4}M{TIP[0] - 8} {y - 4}L{TIP[0]} {y}L{TIP[0] - 8} {y + 4}" class="dim"/>'
                f'<rect x="{(SH[0] + TIP[0]) / 2 - 56}" y="{y - 10}" width="112" height="20" fill="{c["bg"]}"/>'
                f'<text x="{(SH[0] + TIP[0]) / 2}" y="{y + 5}" text-anchor="middle" class="mono">{esc(cote)}</text>')
    body.append(f'<g class="note">{"".join(note)}</g>')

    # nomenclature (fixe) : un bandeau sous la cote, la droite du plan reste libre
    # pour la vue éclatée
    x, yy, bom = 42.0, GROUND + 60, []
    bom.append(f'<text x="{x}" y="{yy}" class="annot">{bom_title}</text>')
    x += len(bom_title) * 13 * 0.6 + 13 * 1.5 + 22
    for n, _k, name, *_r in PARTS:
        bom.append(f'<text x="{x:.1f}" y="{yy}" class="mono" style="fill:{c["sun_text"]}">{n}</text>'
                   f'<text x="{x + 19:.1f}" y="{yy}" class="mono">{esc(name)}</text>')
        x += 19 + len(name) * 16 * 0.6 + 17
    body.append("".join(bom))

    head = (f'<text x="42" y="36" class="cart">{cart}</text>'
            f'<text x="{W - 42}" y="36" text-anchor="end" class="annot">{esc(meta)}</text>')

    mono_text = cart + meta + cote + bom_title + "".join(p[2] for p in PARTS) + "123456"
    fonts = fonts_for(mono=mono_text)
    alt = ("Plan d'un bras robot en vue éclatée : socle, moteur d'épaule, bras, coude, avant-bras "
           "et pince glissent le long de leurs lignes d'axe et s'assemblent, puis la pince se ferme ; "
           "repères de nomenclature et cote de portée.")
    defs = (f'<defs><pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<rect width="6" height="6" fill="{c["bg"]}"/><line x1="0" y1="0" x2="0" y2="6" stroke="{stroke}" '
            f'stroke-width="1" opacity=".45"/></pattern></defs>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'role="img" aria-labelledby="t">\n<title id="t">{esc(alt)}</title>\n'
            f"<style>{fonts}{css}{keyframes()}</style>\n{defs}\n"
            f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="{c["bg"]}" stroke="{c["line"]}"/>\n'
            + head + "\n" + "\n".join(body) + "\n</svg>\n")


def main() -> None:
    for mode in PALETTE:
        path = ASSETS / f"scene-{mode}.svg"
        path.write_text(render(mode), encoding="utf-8")
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.1f} Ko")


if __name__ == "__main__":
    main()
