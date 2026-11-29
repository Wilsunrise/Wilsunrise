"""Petit bouton « LinkedIn » du README, en SVG statique (clair et sombre).

Dessin sobre dans le style de DESIGN.md : pastille au bord `line`, texte IBM Plex Mono
en `ink`, flèche sortante en `sun`. Police en sous-ensemble WOFF2 inline, aucune
ressource externe, pas d'animation. Sorties : assets/linkedin-{light,dark}.svg.

Usage : python generator/button.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, PALETTE, fonts_for  # noqa: E402

W, H = 132, 36
TEXT = "LinkedIn"


def svg(mode: str) -> str:
    p = PALETTE[mode]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="t">'
        f'<title id="t">LinkedIn de Wilson Sevou</title>'
        f'<style>{fonts_for(mono=TEXT)}text{{font-family:\'Plex Mono\',monospace;font-size:15px}}</style>'
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="{(H - 1) / 2}" fill="{p["bg"]}" '
        f'stroke="{p["line"]}"/>'
        f'<text x="18" y="23" fill="{p["ink"]}">{TEXT}</text>'
        # flèche sortante (tracé vectoriel, la police n'est pas sollicitée)
        f'<path d="M100 23 L110 13 M103 13 H110 V20" fill="none" stroke="{p["sun"]}" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'</svg>\n'
    )


def main() -> None:
    for mode in ("light", "dark"):
        path = ASSETS / f"linkedin-{mode}.svg"
        path.write_text(svg(mode), encoding="utf-8")
        print(f"{path}  {path.stat().st_size} octets")


if __name__ == "__main__":
    main()
