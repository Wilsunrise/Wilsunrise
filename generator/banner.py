"""Bannière « sunrise » du profil (feuille 01), en versions claire et sombre.

Données réelles, recalculées chaque jour pour l'ESTIA à Bidart :
- jour : heure du lever du soleil ;
- nuit : heure de l'aube nautique (soleil à −12° sous l'horizon).

Sortie : assets/banner-light.svg et assets/banner-dark.svg.
Aucune ressource externe : polices IBM Plex en sous-ensemble WOFF2, inline en base64.

Usage : python generator/banner.py [--date AAAA-MM-JJ] [--out assets]
"""

from __future__ import annotations

import argparse
import base64
import io
import logging
import random
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import dawn, sunrise
from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = Path(__file__).resolve().parent / "fonts"

# ESTIA, Bidart
LAT, LON = 43.44, -1.55
TZ = ZoneInfo("Europe/Paris")
NAUTICAL = 12  # degrés sous l'horizon

W, H = 840, 260
HORIZON = 190
SUN_X = 660

logging.getLogger("fontTools.subset").setLevel(logging.ERROR)

PALETTES = {
    "light": {
        "bg": "#FBF6EF", "ink": "#1C1F26", "muted": "#5B6170", "sun": "#E2551B",
        "sun_text": "#B23E0E", "line": "#C9BBAA", "horizon": "#1C1F26",
    },
    "dark": {
        "bg": "#0A0F1E", "ink": "#E8ECF2", "muted": "#8F9AAD", "sun": "#F59A4A",
        "sun_text": "#F7AE6B", "line": "#2C3752", "horizon": "#F59A4A", "star": "#F3E7C9",
    },
}


# --------------------------------------------------------------------------- données

def sun_data(day: date) -> dict[str, str]:
    obs = Observer(latitude=LAT, longitude=LON)
    rise = sunrise(obs, date=day, tzinfo=TZ)
    naut = dawn(obs, date=day, tzinfo=TZ, depression=NAUTICAL)
    return {"sunrise": rise.strftime("%H:%M"), "nautical": naut.strftime("%H:%M")}


# --------------------------------------------------------------------------- polices

def font_face(family: str, ttf: str, text: str, weight: int = 400) -> str:
    """Sous-ensemble WOFF2 limité aux glyphes de `text`, en @font-face base64."""
    # recalcTimestamp=False : head.modified reste celui du fichier source,
    # sinon chaque génération produit une police différente (et un commit inutile).
    font = TTFont(FONTS / ttf, recalcTimestamp=False)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga", "tnum"]
    opts.name_IDs = []
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(text=text)
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return (f"@font-face{{font-family:'{family}';font-weight:{weight};"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2');}}")


# --------------------------------------------------------------------------- dessin

def stars(seed: int = 1952) -> list[tuple[float, float, float]]:
    """Positions fixes, au-dessus de l'horizon, hors de la zone de texte."""
    rng = random.Random(seed)
    out: list[tuple[float, float, float]] = []
    while len(out) < 16:
        x, y = rng.uniform(400, 828), rng.uniform(14, HORIZON - 14)
        if y < 58 and x > 470:            # coordonnées en haut à droite
            continue
        if any((x - a) ** 2 + (y - b) ** 2 < 34 ** 2 for a, b, _ in out):
            continue
        out.append((round(x, 1), round(y, 1), round(rng.choice([0.9, 1.1, 1.3, 1.6]), 1)))
    return out


def css(mode: str, rise_px: int) -> str:
    """Mise en place unique (tout est en place à 3,6 s), puis seulement
    le scintillement des étoiles (nuit) ou une lueur très lente (jour)."""
    if mode == "dark":
        after = (
            ".tw{animation:tw 7s ease-in-out infinite alternate}"
            ".tw:nth-child(3n){animation-duration:9s;animation-delay:-3s}"
            ".tw:nth-child(3n+1){animation-duration:6s;animation-delay:-5s}"
            "@keyframes tw{from{opacity:.25}to{opacity:.95}}"
        )
    else:
        after = (".breathe{animation:breathe 12s ease-in-out 3.6s infinite alternate}"
                 "@keyframes breathe{from{opacity:.5}to{opacity:1}}")
    # État par défaut = état final (figé si prefers-reduced-motion).
    return (
        ".draw{stroke-dasharray:1;stroke-dashoffset:0}.breathe{opacity:.75}"
        "@media (prefers-reduced-motion:no-preference){"
        ".hz{animation:draw 1.2s cubic-bezier(.3,.7,.4,1) both}"
        ".grid{animation:draw 1.6s ease-out .2s both}"
        ".late{animation:draw 1s ease-in-out 2s both}"
        ".sun{animation:rise 2.6s cubic-bezier(.2,.7,.3,1) both}"
        ".cote{animation:fade .9s ease-out 2.7s both}"
        "@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}"
        f"@keyframes rise{{from{{transform:translateY({rise_px}px)}}to{{transform:translateY(0)}}}}"
        "@keyframes fade{from{opacity:0}to{opacity:1}}"
        f"{after}}}"
    )


def render(mode: str, day: date, data: dict[str, str]) -> str:
    p = PALETTES[mode]
    dark = mode == "dark"

    cartouche = "WILSUNRISE / 01"
    coords = f"BIDART · 43.44°N 1.55°W · {day:%d.%m.%Y}"
    name = "Wilson Sevou"
    subtitle = "Étudiant ingénieur · ESTIA"
    tagline = "mécatronique — ia — outils et logiciels"
    label = (f"soleil −{NAUTICAL}° · aube nautique {data['nautical']}" if dark
             else f"lever {data['sunrise']}")

    mono_text = cartouche + coords + tagline + label + "0123456789"
    fonts = (font_face("Plex Sans SB", "IBMPlexSans-SemiBold.ttf", name, 600)
             + font_face("Plex Sans", "IBMPlexSans-Regular.ttf", subtitle)
             + font_face("Plex Mono", "IBMPlexMono-Regular.ttf", mono_text))

    mono = "font-family:'Plex Mono',ui-monospace,monospace"
    sans = "font-family:'Plex Sans',system-ui,sans-serif"
    sans_sb = "font-family:'Plex Sans SB',system-ui,sans-serif;font-weight:600"

    # Soleil : centré sur l'horizon le jour, 40 sous l'horizon la nuit.
    if dark:
        cy, radii, opac, rise_px = HORIZON + 40, [62, 80, 100, 124], [.75, .5, .3, .16], 50
    else:
        cy, radii, opac, rise_px = HORIZON, [46, 62, 80, 100], [1, .55, .3, .15], 70

    def ring(r: float, o: float, w: float) -> str:
        # Cercle en deux arcs : rendu identique partout.
        return (f'<path d="M{SUN_X - r} {cy}a{r} {r} 0 1 0 {2 * r} 0a{r} {r} 0 1 0 {-2 * r} 0" '
                f'fill="none" stroke="{p["sun"]}" stroke-width="{w}" opacity="{o}"/>')

    rings = "".join(ring(r, o, 1.5 if i == 0 and not dark else 1.2 if dark else 1)
                    for i, (r, o) in enumerate(zip(radii, opac)))
    disc = "" if dark else f'<circle cx="{SUN_X}" cy="{cy}" r="30" fill="{p["sun"]}"/>'

    x1, x2 = SUN_X - 100, SUN_X + 100  # tangentes au cercle extérieur (jour)
    # Lignes posées dans les blancs de la composition : elles ne croisent aucun texte.
    construction = [f"M0 60H{W}", f"M0 162H{W}", f"M{x1} 60V{HORIZON}", f"M{x2} 60V{HORIZON}"]
    mask_paths = "".join(f'<path class="draw grid" d="{d}" pathLength="1"/>' for d in construction)
    dashed = "".join(f'<path d="{d}"/>' for d in construction)

    if dark:
        cote = ""
    else:
        y = HORIZON + 22
        cote = (
            f'<g fill="none" stroke="{p["muted"]}" stroke-width="1">'
            f'<path class="draw late" d="M{x1} {HORIZON + 6}V{HORIZON + 30}" pathLength="1"/>'
            f'<path class="draw late" d="M{x2} {HORIZON + 6}V{HORIZON + 30}" pathLength="1"/>'
            f'<path class="draw late" d="M{x1} {y}H{x2}" pathLength="1"/>'
            f'<path class="cote" d="M{x1 + 7} {y - 4}l-7 4 7 4M{x2 - 7} {y - 4}l7 4-7 4"/>'
            "</g>"
        )
    label_x, anchor = (798, "end") if dark else (SUN_X, "middle")
    cote_label = (f'<text class="cote" x="{label_x}" y="{HORIZON + 50}" text-anchor="{anchor}" '
                  f'style="{mono};font-size:16px" fill="{p["muted"]}">{label}</text>')

    if dark:
        background = (
            '<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#0A0F1E"/><stop offset=".55" stop-color="#121A33"/>'
            f'<stop offset="{HORIZON / H:.3f}" stop-color="#3A2A3A"/>'
            f'<stop offset="{HORIZON / H + .001:.3f}" stop-color="#0A0F1E"/></linearGradient>'
            f'<radialGradient id="glow" cx="{SUN_X}" cy="{HORIZON}" r="230" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{p["sun"]}" stop-opacity=".22"/>'
            f'<stop offset="1" stop-color="{p["sun"]}" stop-opacity="0"/></radialGradient>'
        )
        fill = "url(#sky)"
        glow = f'<rect width="{W}" height="{HORIZON}" fill="url(#glow)"/>'
        star_svg = (f'<g fill="{p["star"]}">'
                    + "".join(f'<circle class="tw" cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in stars())
                    + "</g>")
    else:
        background = (
            f'<radialGradient id="glow" cx="{SUN_X}" cy="{HORIZON}" r="200" gradientUnits="userSpaceOnUse">'
            f'<stop offset="0" stop-color="{p["sun"]}" stop-opacity=".16"/>'
            f'<stop offset="1" stop-color="{p["sun"]}" stop-opacity="0"/></radialGradient>'
        )
        fill, star_svg = p["bg"], ""
        glow = f'<rect class="breathe" width="{W}" height="{HORIZON}" fill="url(#glow)"/>'

    alt = ("Wilson Sevou, étudiant ingénieur à l'ESTIA. "
           + (f"Ciel de fin de nuit à Bidart, aube nautique à {data['nautical']}."
              if dark else f"Lever du soleil sur l'horizon de Bidart à {data['sunrise']}."))

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-labelledby="t">
<title id="t">{alt}</title>
<style>{fonts}{css(mode, rise_px)}</style>
<defs>
{background}
<clipPath id="sky-clip"><rect width="{W}" height="{HORIZON}"/></clipPath>
<mask id="build" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">
<g fill="none" stroke="#fff" stroke-width="4">{mask_paths}</g>
</mask>
</defs>
<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="6" fill="{fill}" stroke="{p["line"]}"/>
{glow}
{star_svg}
<g fill="none" stroke="{p["line"]}" stroke-width="1" stroke-dasharray="2 6" mask="url(#build)">{dashed}</g>
<g clip-path="url(#sky-clip)"><g class="sun">{rings}{disc}</g></g>
<path class="draw hz" d="M0 {HORIZON}H{W}" pathLength="1" stroke="{p["horizon"]}" stroke-width="1.5" fill="none"{' opacity=".9"' if dark else ''}/>
{cote}
{cote_label}
<text x="42" y="44" style="{mono};font-size:13px;letter-spacing:1.5px" fill="{p["sun_text"]}">{cartouche}</text>
<text x="798" y="44" text-anchor="end" style="{mono};font-size:13px" fill="{p["muted"]}">{coords}</text>
<text x="40" y="108" style="{sans_sb};font-size:56px;letter-spacing:-.5px" fill="{p["ink"]}">{name}</text>
<text x="42" y="146" style="{sans};font-size:22px" fill="{p["muted"]}">{subtitle}</text>
<text x="42" y="{HORIZON + 50}" style="{mono};font-size:16px" fill="{p["muted"]}">{tagline}</text>
</svg>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    args = ap.parse_args()

    data = sun_data(args.date)
    args.out.mkdir(parents=True, exist_ok=True)
    for mode in PALETTES:
        path = args.out / f"banner-{mode}.svg"
        path.write_text(render(mode, args.date, data), encoding="utf-8")
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.1f} Ko")
    print(f"{args.date}  lever {data['sunrise']}  aube nautique {data['nautical']}")


if __name__ == "__main__":
    main()
