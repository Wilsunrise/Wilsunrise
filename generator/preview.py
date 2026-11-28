"""Captures Playwright des images du profil, comme sur GitHub (balise <img>, 840 px).

Moteurs : Chromium et WebKit. Thèmes : clair et sombre. Instants au choix
(par défaut 0,5 s, 2 s, 4 s), plus une capture avec prefers-reduced-motion
(état final figé) et une planche récapitulative par moteur.

Usage : python generator/preview.py [--asset banner] [--times 0.5 2 4] [--out notes/shots]
        --asset accepte un préfixe de fichier de assets/ : banner, card-now, …
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE_BG = {"light": "#ffffff", "dark": "#0d1117"}  # fonds de page GitHub
PAD = 24


def svg_height(path: Path) -> int:
    m = re.search(r'viewBox="0 0 (\d+) (\d+)"', path.read_text(encoding="utf-8")[:400])
    return int(m.group(2)) if m else 300


def html(svg: Path, mode: str) -> str:
    return (f"<!doctype html><body style='margin:0;padding:{PAD}px;background:{PAGE_BG[mode]}'>"
            f"<img id='b' src='{svg.as_uri()}' width='840' alt=''></body>")


def sheet(out: Path, asset: str, engine: str, labels: list[str]) -> Path:
    from PIL import Image, ImageDraw  # outil local seulement

    ims = [(lbl, Image.open(out / f"{asset}-{engine}-{lbl}.png").convert("RGB")) for lbl in labels]
    w, h = ims[0][1].size
    page = Image.new("RGB", (w * 2, (h + 22) * (len(labels) // 2)), "#888")
    draw = ImageDraw.Draw(page)
    for i, (lbl, im) in enumerate(ims):
        col, row = i // (len(labels) // 2), i % (len(labels) // 2)
        page.paste(im, (col * w, row * (h + 22) + 22))
        draw.text((col * w + 8, row * (h + 22) + 5), f"{engine} {lbl}", fill="black")
    path = out / f"sheet-{asset}-{engine}.png"
    page.save(path)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", default="banner")
    ap.add_argument("--times", type=float, nargs="+", default=[0.5, 2, 4])
    ap.add_argument("--out", type=Path, default=ROOT / "notes" / "shots")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    labels = [f"{m}-{t:g}s" for m in ("light", "dark") for t in args.times]
    labels = ([lbl for lbl in labels if lbl.startswith("light")] + ["light-reduced"]
              + [lbl for lbl in labels if lbl.startswith("dark")] + ["dark-reduced"])

    with sync_playwright() as pw:
        for engine in (pw.chromium, pw.webkit):
            browser = engine.launch()
            for mode in ("light", "dark"):
                svg = ROOT / "assets" / f"{args.asset}-{mode}.svg"
                size = {"width": 840 + 2 * PAD, "height": svg_height(svg) + 2 * PAD}
                for reduced in (False, True):
                    ctx = browser.new_context(viewport=size, color_scheme=mode,
                                              reduced_motion="reduce" if reduced else "no-preference")
                    page = ctx.new_page()
                    base = args.out / f"{args.asset}-{engine.name}-{mode}"
                    if reduced:
                        # L'émulation de Playwright n'atteint pas le document SVG chargé
                        # par un <img> : on ouvre le SVG directement, sur le fond de page GitHub.
                        page.goto(svg.as_uri())
                        page.screenshot(path=f"{base}-reduced.png")
                    else:
                        tmp = args.out / f"_{engine.name}-{mode}.html"
                        tmp.write_text(html(svg, mode), encoding="utf-8")
                        page.goto(tmp.as_uri())
                        page.evaluate("document.getElementById('b').decode()")
                        elapsed = 0.0
                        for t in args.times:
                            page.wait_for_timeout((t - elapsed) * 1000)
                            elapsed = t
                            page.screenshot(path=f"{base}-{t:g}s.png")
                        tmp.unlink()
                    ctx.close()
            browser.close()
            # Les captures « reduced » n'ont pas de marge : on les recadre à la même taille.
            from PIL import Image
            for mode in ("light", "dark"):
                p = args.out / f"{args.asset}-{engine.name}-{mode}-reduced.png"
                im = Image.open(p).convert("RGB")
                framed = Image.new("RGB", (im.width, im.height), PAGE_BG[mode])
                framed.paste(im.crop((0, 0, im.width - 2 * PAD, im.height - 2 * PAD)), (PAD, PAD))
                framed.save(p)
            print(sheet(args.out, args.asset, engine.name, labels).relative_to(ROOT))


if __name__ == "__main__":
    main()
