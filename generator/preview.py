"""Captures Playwright de la bannière, comme sur GitHub (balise <img>, 840 px).

Moteurs : Chromium et WebKit. Thèmes : clair et sombre. Instants : 0,5 s, 2 s, 4 s,
plus une capture avec prefers-reduced-motion (état final figé).

Usage : python generator/preview.py [--out notes/shots]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE_BG = {"light": "#ffffff", "dark": "#0d1117"}  # fonds de page GitHub
TIMES = [0.5, 2, 4]


def html(mode: str) -> str:
    svg = (ROOT / "assets" / f"banner-{mode}.svg").as_uri()
    return (f"<!doctype html><body style='margin:0;padding:24px;background:{PAGE_BG[mode]}'>"
            f"<img id='b' src='{svg}' width='840' alt=''></body>")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "notes" / "shots")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        for engine in (pw.chromium, pw.webkit):
            browser = engine.launch()
            for mode in ("light", "dark"):
                for reduced in (False, True):
                    ctx = browser.new_context(
                        viewport={"width": 888, "height": 308},
                        color_scheme=mode,
                        reduced_motion="reduce" if reduced else "no-preference",
                    )
                    page = ctx.new_page()
                    tmp = args.out / f"_{engine.name}-{mode}.html"
                    tmp.write_text(html(mode), encoding="utf-8")
                    page.goto(tmp.as_uri())
                    page.evaluate("document.getElementById('b').decode()")
                    if reduced:
                        # L'émulation de Playwright n'atteint pas le document SVG
                        # chargé par un <img> : on ouvre le SVG directement.
                        page.goto((ROOT / "assets" / f"banner-{mode}.svg").as_uri())
                        page.screenshot(path=args.out / f"{engine.name}-{mode}-reduced.png")
                    else:
                        elapsed = 0
                        for t in TIMES:
                            page.wait_for_timeout((t - elapsed) * 1000)
                            elapsed = t
                            page.screenshot(path=args.out / f"{engine.name}-{mode}-{t}s.png")
                    ctx.close()
                    tmp.unlink()
            browser.close()
    print(f"captures dans {args.out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
