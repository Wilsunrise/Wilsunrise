"""Rend le suiveur solaire 3D (generator/tracker3d/) image par image, puis encode.

Pas de temps réel : chaque image avance le temps d'un pas fixe (1/fps), la page
three.js rend dans Chromium headless (Playwright) avec un suréchantillonnage ×2.

- Position du soleil : astral, pour l'ESTIA à Bidart, à la date donnée (comme banner.py).
  Jour : de lever + 4 min à lever + 28 min, le panneau suit le soleil.
  Nuit : avant l'aube (aube nautique − 10 min), le panneau attend en position de
  réveil, vertical, face à l'azimut du lever.
- Boucle raccord : la caméra fait un aller-retour (cosinus, période = boucle) ; le soleil,
  lui, avance, donc on rend une seconde de plus et on la fond dans le début.
- Sorties : assets/tracker-{light,dark}.webp (README) et, pour comparaison,
  notes/render/tracker-{light,dark}.apng (non versionné).

Prérequis : cd generator/tracker3d && npm install  (three.js, version fixée)
Usage : python generator/render3d.py [--variant day night] [--seconds 7] [--fps 24]
"""

from __future__ import annotations

import argparse
import base64
import math
import mimetypes
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from astral import Observer
from astral.sun import azimuth, dawn, elevation, sunrise
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SCENE = ROOT / "generator" / "tracker3d"
LAT, LON = 43.44, -1.55              # ESTIA, Bidart (comme banner.py)
TZ = ZoneInfo("Europe/Paris")
HOST = "http://tracker.local/"
NAME = {"day": "light", "night": "dark"}


def sun_track(variant: str, day: date, frames: int, loop_frames: int) -> list[dict]:
    obs = Observer(latitude=LAT, longitude=LON)
    rise = sunrise(obs, date=day, tzinfo=TZ)
    rise_az = azimuth(obs, rise)
    out = []
    for k in range(frames):
        u = k / loop_frames
        if variant == "day":
            t = rise + timedelta(minutes=4 + 24 * u)
            az, el = azimuth(obs, t), elevation(obs, t)
            out.append({"u": u, "sunAz": az, "sunEl": el, "panelAz": az, "panelEl": max(el, 0.0), "t": t})
        else:
            t = dawn(obs, date=day, tzinfo=TZ, depression=12) - timedelta(minutes=10)
            out.append({"u": u, "sunAz": azimuth(obs, t), "sunEl": elevation(obs, t),
                        "panelAz": rise_az, "panelEl": 0.0, "t": t})
    return out


def serve(route):
    rel = route.request.url.removeprefix(HOST).split("?")[0]
    path = (SCENE / rel).resolve()
    if SCENE not in path.parents or not path.is_file():
        return route.fulfill(status=404, body="")
    ctype = "text/javascript" if path.suffix == ".js" else (mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    route.fulfill(status=200, body=path.read_bytes(), headers={"content-type": ctype})


def render(variant: str, args, frames_dir: Path) -> tuple[list[Path], float]:
    n = round(args.seconds * args.fps)
    extra = round(args.fade * args.fps)
    track = sun_track(variant, args.date, n + extra, n)
    s0 = track[0]
    print(f"{variant}: soleil az {s0['sunAz']:.1f}° el {s0['sunEl']:.2f}° → "
          f"az {track[n - 1]['sunAz']:.1f}° el {track[n - 1]['sunEl']:.2f}° ({s0['t']:%H:%M} heure de Paris)")
    cam_az = s0["sunAz"] + 50               # caméra côté soleil : les cellules sont visibles
    a = math.radians(cam_az)
    setup = {
        "variant": variant, "width": args.width, "height": args.height, "scale": args.scale,
        "fov": 33, "camAz": cam_az, "camSwing": 12, "camDist": 11.5, "camH": 1.6, "lookH": 2.45,
        "lookSide": -2.6,
        # orientations fixes (rad) : coffret face caméra, câble et moteur de profil
        "boxAngle": math.pi - a,
        "cableAngle": math.atan2(-math.cos(a - 0.9), math.sin(a - 0.9)),
        "driveAngle": math.pi / 2 - (a + 1.0),
    }
    frames_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    t0 = time.perf_counter()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist",
                                          "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": args.width, "height": args.height})
        page.on("console", lambda m: m.type in ("error", "warning") and print("  [page]", m.text))
        page.on("pageerror", lambda e: print("  [page error]", e))
        page.route(HOST + "**", serve)
        page.goto(HOST + "scene.html")
        page.wait_for_function("window.ready === true")
        print("  WebGL :", page.evaluate("""() => { const g = document.createElement('canvas').getContext('webgl2');
            const e = g.getExtension('WEBGL_debug_renderer_info'); return e ? g.getParameter(e.UNMASKED_RENDERER_WEBGL) : '?'; }"""))
        page.evaluate("o => window.setup(o)", setup)
        for k, st in enumerate(track):
            if (args.limit and k >= args.limit) or (args.pick and k not in args.pick):
                continue
            st = {key: v for key, v in st.items() if key != "t"}
            url = page.evaluate("p => window.renderFrame(p)", st)
            path = frames_dir / f"{k:04d}.png"
            path.write_bytes(base64.b64decode(url.split(",", 1)[1]))
            paths.append(path)
            if k % 24 == 0:
                print(f"  image {k + 1}/{len(track)}  {time.perf_counter() - t0:.0f} s")
        browser.close()
    return paths, time.perf_counter() - t0


def loop_frames(paths: list[Path], n: int) -> list[Image.Image]:
    """Les `extra` dernières images (au-delà de la boucle) se fondent dans les premières."""
    ims = [Image.open(p).convert("RGB") for p in paths]
    if len(ims) <= n:
        return ims
    extra = len(ims) - n
    out = ims[:n]
    for i in range(extra):
        w = (i + 0.5) / extra
        w = w * w * (3 - 2 * w)
        out[i] = Image.blend(ims[n + i], ims[i], w)
    return out


def durations(n: int, fps: int) -> list[int]:
    """Millisecondes entières dont la somme tombe juste (24 i/s → 42, 42, 41…)."""
    return [round((i + 1) * 1000 / fps) - round(i * 1000 / fps) for i in range(n)]


def encode(ims: list[Image.Image], fps: int, webp: Path, apng: Path | None, quality: int) -> dict:
    d = durations(len(ims), fps)
    t0 = time.perf_counter()
    webp.parent.mkdir(parents=True, exist_ok=True)
    ims[0].save(webp, save_all=True, append_images=ims[1:], duration=d, loop=0,
                quality=quality, method=6, lossless=False)
    res = {"webp": webp.stat().st_size, "webp_s": time.perf_counter() - t0}
    if apng:
        t0 = time.perf_counter()
        apng.parent.mkdir(parents=True, exist_ok=True)
        ims[0].save(apng, format="PNG", save_all=True, append_images=ims[1:], duration=d, loop=0,
                    optimize=False, compress_level=9)
        res |= {"apng": apng.stat().st_size, "apng_s": time.perf_counter() - t0}
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", nargs="+", default=["day", "night"], choices=["day", "night"])
    ap.add_argument("--date", type=date.fromisoformat, default=datetime.now(TZ).date())
    ap.add_argument("--seconds", type=float, default=7)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--fade", type=float, default=1.0, help="durée du fondu de raccord (s)")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=600)
    ap.add_argument("--scale", type=int, default=2, help="suréchantillonnage")
    ap.add_argument("--quality", type=int, default=70)
    ap.add_argument("--limit", type=int, default=0, help="n'en rendre que N (essai)")
    ap.add_argument("--pick", type=int, nargs="*", default=[], help="essai : n'en rendre que ces indices")
    ap.add_argument("--still", action="store_true", help="essai : images seules, pas d'encodage")
    ap.add_argument("--no-apng", action="store_true")
    args = ap.parse_args()

    work = ROOT / "notes" / "render"
    for v in args.variant:
        paths, secs = render(v, args, work / f"frames-{v}")
        print(f"{v}: {len(paths)} images rendues en {secs:.0f} s ({secs / max(len(paths), 1):.2f} s/image)")
        if args.still:
            continue
        n = round(args.seconds * args.fps)
        res = encode(loop_frames(paths, n), args.fps, ROOT / "assets" / f"tracker-{NAME[v]}.webp",
                     None if args.no_apng else work / f"tracker-{NAME[v]}.apng", args.quality)
        print(f"{v}: WebP {res['webp'] / 1e6:.2f} Mo ({res['webp_s']:.0f} s)"
              + (f", APNG {res['apng'] / 1e6:.1f} Mo ({res['apng_s']:.0f} s)" if "apng" in res else ""))


if __name__ == "__main__":
    main()
