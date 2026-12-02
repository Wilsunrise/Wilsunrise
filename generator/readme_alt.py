"""Met à jour le README d'après les images et les données du jour.

1. Texte alternatif de chaque image, recopié depuis son SVG (<title>) ou, pour les WebP,
   depuis data/<image>.json (clé « alt »). Un SVG affiché par <img> n'expose pas son
   <title> aux lecteurs d'écran : seul l'attribut alt compte. Si la version sombre d'un
   SVG dit autre chose, ses phrases propres sont ajoutées après « En mode sombre : ».
2. Paramètre ?v=AAAA-MM-JJ des WebP de la branche live-assets : il change chaque jour, ce
   qui force le cache d'images de GitHub (camo) à recharger les fichiers du jour. La voiture
   (cfd/cfd-car-3d.webp) et l'avion (cfd/plane/plane-3d.webp), calculés à la demande, prennent la date
   de leur rendu et leur texte alternatif dans data/cfd.json et data/plane.json.
3. Valeurs du jour dans la section « Comment c'est calculé » : texte entre des marqueurs
   <!--nom--> … <!--/nom-->.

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
LIVE_URL = "https://raw.githubusercontent.com/Wilsunrise/Wilsunrise/live-assets/"
PIECES = {   # données → image calculée à la demande
    name: re.compile(r'(<img src="' + re.escape(LIVE_URL) + path + r')\?v=[\w-]+("[^>]*?\balt=")([^"]*)(")')
    for name, path in (("cfd", r"cfd/cfd-car-3d\.webp"), ("plane", r"cfd/plane/plane-3d\.webp"))
}
IMG = re.compile(r'(<img src="(?:assets/|' + re.escape(LIVE_URL) + r')([\w-]+)-light\.(?:svg|webp)'
                 r'(?:\?v=[\w-]+)?"[^>]*?\balt=")([^"]*)(")')


def data(name: str) -> dict:
    p = ROOT / "data" / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def svg_title(path: Path) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", path.read_text(encoding="utf-8"), re.S)
    return unescape(m.group(1)).strip() if m else ""


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=\.)\s+", text) if s]


def alt_for(asset: str) -> str | None:
    light, dark = ASSETS / f"{asset}-light.svg", ASSETS / f"{asset}-dark.svg"
    if not light.exists():
        return data(asset).get("alt")
    alt = svg_title(light)
    if dark.exists():
        extra = [s for s in sentences(svg_title(dark)) if s not in sentences(alt)]
        if extra:
            first = extra[0][0].lower() + extra[0][1:]
            alt += " En mode sombre : " + " ".join([first] + extra[1:])
    return alt or None


def fr(x: float, n: int) -> str:
    return f"{x:.{n}f}".replace(".", ",")


def markers() -> dict[str, str]:
    r, f = data("reentry"), data("flow")
    out = {}
    if r:
        out["mach"] = fr(r["mach"], 2)
        out["standoff"] = fr(r["standoff_capsule_over_d"], 2)
        g = r.get("billig_gap_pct", r["validation_cylinder"][-1]["gap_pct"])
        out["billig"] = ("+" if g >= 0 else "−") + fr(abs(g), 1) + " %"
    if f:
        out["alpha"] = fr(f["alpha_deg"], 1)
    c = data("cfd")
    if c:
        out["cx"] = fr(c["cx"], 3)
        out["cells"] = fr(c["cells_half_model"] / 1e6, 2)
    n = data("nuit")
    if n:
        out["nuit_alpha"] = str(n["alpha_deg"])
        out["nuit_cz"] = fr(n["cz"], 2)
        out["nuit_cx"] = fr(n["cx"], 3)
    a = data("plane")
    if a:
        out["cz"] = fr(a["cz"], 2)
        out["cx_plane"] = fr(a["cx"], 3)
        out["cells_plane"] = fr(a["cells_half_model"] / 1e6, 2)
        out["iter_plane"] = str(a["iterations"])
    return out


def main() -> None:
    text = README.read_text(encoding="utf-8")

    def repl(m: re.Match) -> str:
        alt = alt_for(m.group(2))
        return m.group(1) + escape(alt, quote=False).replace('"', "&quot;") + m.group(4) if alt else m.group(0)

    new = IMG.sub(repl, text)
    day = data("reentry").get("date")
    if day:
        new = re.sub(r"(" + re.escape(LIVE_URL) + r"[\w-]+\.webp)\?v=[\w-]+", rf"\1?v={day}", new)
    for name, rx in PIECES.items():       # voiture, avion : calculés à la demande, date et alt propres
        c = data(name)
        if c:
            alt = escape(c["alt"], quote=False).replace('"', "&quot;")
            new = rx.sub(lambda m, c=c, alt=alt: f'{m.group(1)}?v={c["date"]}{m.group(2)}{alt}{m.group(4)}', new)
    for name, value in markers().items():
        new = re.sub(rf"(<!--{name}-->).*?(<!--/{name}-->)", lambda m: m.group(1) + value + m.group(2), new)
    if new != text:
        README.write_text(new, encoding="utf-8")
        print("README.md : mis à jour (textes alternatifs, date des images, valeurs du jour)")
    else:
        print("README.md : rien à changer")


if __name__ == "__main__":
    main()
