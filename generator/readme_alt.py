"""Recopie le texte alternatif de chaque image du README depuis son SVG.

Un SVG affiché par <img> n'expose pas son <title> aux lecteurs d'écran : seul l'attribut
alt compte. Chaque générateur écrit déjà dans <title> une phrase avec les chiffres du
jour ; ce script la reporte dans l'alt de l'<img> correspondant (version claire).
Si la version sombre dit autre chose (la bannière : aube nautique au lieu du lever),
ses phrases propres sont ajoutées après « En mode sombre : ».

Images WebP (simulation) : pas de <title> possible, l'alt est lu dans data/<image>.json
(clé « alt »), écrit par le générateur.

Lancé chaque nuit après les générateurs, avant le test anti-fuite.

Usage : python generator/readme_alt.py
"""

from __future__ import annotations

import json
import re
import sys
from html import escape, unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, ROOT  # noqa: E402

README = ROOT / "README.md"
IMG = re.compile(r'(<img src="assets/([\w-]+)-light\.(?:svg|webp)"[^>]*?\balt=")([^"]*)(")')


def svg_title(path: Path) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", path.read_text(encoding="utf-8"), re.S)
    return unescape(m.group(1)).strip() if m else ""


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=\.)\s+", text) if s]


def alt_for(asset: str) -> str | None:
    light, dark = ASSETS / f"{asset}-light.svg", ASSETS / f"{asset}-dark.svg"
    if not light.exists():
        meta = ROOT / "data" / f"{asset}.json"
        return json.loads(meta.read_text(encoding="utf-8")).get("alt") if meta.exists() else None
    alt = svg_title(light)
    if dark.exists():
        extra = [s for s in sentences(svg_title(dark)) if s not in sentences(alt)]
        if extra:
            first = extra[0][0].lower() + extra[0][1:]
            alt += " En mode sombre : " + " ".join([first] + extra[1:])
    return alt or None


def main() -> None:
    text = README.read_text(encoding="utf-8")

    def repl(m: re.Match) -> str:
        alt = alt_for(m.group(2))
        return m.group(1) + escape(alt, quote=False).replace('"', "&quot;") + m.group(4) if alt else m.group(0)

    new = IMG.sub(repl, text)
    if new != text:
        README.write_text(new, encoding="utf-8")
        print("README.md : textes alternatifs mis à jour")
    else:
        print("README.md : rien à changer")


if __name__ == "__main__":
    main()
