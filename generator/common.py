"""Éléments partagés par la bannière et les cartes : palette A « Épure » et polices.

Voir DESIGN.md (sections 2 et 3). Les polices sont des sous-ensembles WOFF2
déterministes : même texte en entrée, mêmes octets en sortie.
"""

from __future__ import annotations

import base64
import io
import logging
from html import escape
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONTS = Path(__file__).resolve().parent / "fonts"
ASSETS = ROOT / "assets"
LIVE = ROOT / "live"         # WebP du jour : publiés sur la branche live-assets, jamais sur main

logging.getLogger("fontTools.subset").setLevel(logging.ERROR)

PALETTE = {
    "light": {
        "bg": "#FBF6EF", "ink": "#1C1F26", "muted": "#5B6170", "sun": "#E2551B",
        "sun_text": "#B23E0E", "rose": "#B8395F", "sky": "#2D5FA8", "line": "#C9BBAA",
    },
    "dark": {
        "bg": "#0A0F1E", "ink": "#E8ECF2", "muted": "#8F9AAD", "sun": "#F59A4A",
        "sun_text": "#F7AE6B", "rose": "#E58AA6", "sky": "#86A8E7", "line": "#2C3752",
        "star": "#F3E7C9",
    },
}
DATA_COLORS = ("sun", "rose", "sky")  # puis « autres » en muted

# Couleur fixe par langage, identique sur toutes les cartes (DESIGN.md, 3 couleurs au plus).
# Les autres langages (Markdown, C, CSS, YAML…) et « Autre » sont en muted.
LANG_COLORS = {"Python": "sun", "HTML": "rose", "JavaScript": "sky"}


def lang_color(lang: str | None) -> str:
    return LANG_COLORS.get(lang or "", "muted")

MONTHS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
             "juil.", "août", "sept.", "oct.", "nov.", "déc."]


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


def fonts_for(sans_sb: str = "", sans: str = "", mono: str = "") -> str:
    """@font-face pour les seuls glyphes utilisés (les chiffres sont toujours inclus en mono)."""
    out = ""
    if sans_sb:
        out += font_face("Plex Sans SB", "IBMPlexSans-SemiBold.ttf", sans_sb, 600)
    if sans:
        out += font_face("Plex Sans", "IBMPlexSans-Regular.ttf", sans + "0123456789")
    if mono:
        out += font_face("Plex Mono", "IBMPlexMono-Regular.ttf", mono + "0123456789")
    return out


def esc(s: str) -> str:
    return escape(s, quote=True)


def fr_number(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def sheet_no(asset: str) -> str:
    """Numéro de feuille du cartouche (« 02 ») selon l'ordre réel des images du README (SVG ou WebP).

    Une image pas encore insérée dans le README prend le numéro suivant la dernière.
    """
    import re

    order: list[str] = []
    for name in re.findall(r'assets/([\w-]+)-light\.(?:svg|webp)', (ROOT / "README.md").read_text(encoding="utf-8")):
        if name not in order:
            order.append(name)
    n = order.index(asset) + 1 if asset in order else len(order) + 1
    return f"{n:02d}"
