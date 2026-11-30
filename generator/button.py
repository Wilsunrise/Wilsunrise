"""Petits boutons du README, en SVG statique (clair et sombre) : « LinkedIn » et « Ouvrir la soufflerie 3D ».

Dessin sobre dans le style de DESIGN.md : pastille au bord `line`, texte IBM Plex Mono
en `ink`, flèche sortante en `sun`. Police en sous-ensemble WOFF2 inline, aucune
ressource externe, pas d'animation. Largeur déduite du texte (Plex Mono : 0,6 em par signe).
Sorties : assets/linkedin-{light,dark}.svg, assets/cfd3d-{light,dark}.svg.

Usage : python generator/button.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, PALETTE, fonts_for  # noqa: E402

H = 36
BUTTONS = {   # fichier → (texte, titre accessible)
    "linkedin": ("LinkedIn", "LinkedIn de Wilson Sevou"),
    "cfd3d": ("Ouvrir la soufflerie 3D", "Ouvrir la soufflerie 3D : la voiture et l'avion, à faire tourner dans le navigateur"),
}


def svg(mode: str, text: str = "LinkedIn", title: str = "LinkedIn de Wilson Sevou") -> str:
    p = PALETTE[mode]
    tw = round(len(text) * 15 * 0.6)           # avance de Plex Mono à 15 px
    W = 18 + tw + 14 + 10 + 18                 # marge, texte, espace, flèche, marge (LinkedIn : 132)
    ax = W - 32                                # flèche : 10 × 10, à 22 px du bord droit
    TEXT = text
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="t">'
        f'<title id="t">{title}</title>'
        f'<style>{fonts_for(mono=TEXT)}text{{font-family:\'Plex Mono\',monospace;font-size:15px}}</style>'
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="{(H - 1) / 2}" fill="{p["bg"]}" '
        f'stroke="{p["line"]}"/>'
        f'<text x="18" y="23" fill="{p["ink"]}">{TEXT}</text>'
        # flèche sortante (tracé vectoriel, la police n'est pas sollicitée)
        f'<path d="M{ax} 23 L{ax + 10} 13 M{ax + 3} 13 H{ax + 10} V20" fill="none" stroke="{p["sun"]}" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'</svg>\n'
    )


def main() -> None:
    for name, (text, title) in BUTTONS.items():
        for mode in ("light", "dark"):
            path = ASSETS / f"{name}-{mode}.svg"
            path.write_text(svg(mode, text, title), encoding="utf-8")
            print(f"{path}  {path.stat().st_size} octets")


if __name__ == "__main__":
    main()
