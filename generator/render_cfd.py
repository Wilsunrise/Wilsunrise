"""Rend la voiture ou l'avion et leurs lignes de courant (generator/cfd3d/) image par image, puis encode.

Même principe que render3d.py (branche test/3d-render) : pas de temps réel, chaque image est
calculée à un instant fixe u ∈ [0, 1) de la boucle, la page three.js rend dans Chromium headless
(Playwright) avec un suréchantillonnage ×2, puis l'image est réduite et encodée en WebP.

Boucle raccord exacte : la caméra fait un aller-retour (cosinus, orbite de 2 × camSwing degrés) et
les comètes avancent d'un nombre entier de périodes par boucle : l'image n est l'image 0.

Une seule version (fond noir), valable en clair comme en sombre.

Prérequis : cd generator/cfd3d && npm ci   (three.js, version fixée)
Usage : python generator/render_cfd.py [--piece voiture|avion] --data DIR --out DIR [--still 0 0.33 0.66] [--set clé=valeur …]
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import mimetypes
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SCENE = ROOT / "generator" / "cfd3d"
HOST = "http://cfd.local/"

# Réglages de la scène (unités : mètres, degrés). Modifiables par --set pour les essais.
LOOK = {
    "bg": "#03050a", "glow": "#0f1626", "glowX": 1.0, "glowY": 0.55, "floor": "#2a3854", "floorRadius": 3.4,
    "ground": -0.3176, "shadow": 0.8, "reflection": 0.38,
    "carColor": "#1c222c", "cpStops": [[0.12, "#b8a04a"], [0.35, "#e2b734"], [0.65, "#e87a2a"], [0.95, "#e0461e"]], "cpCold": "#2f6bff",
    "cpTint": 0.72, "cpFrom": 0.08, "cpFade": 0.2, "cpTintCold": 0.2, "cpGlow": 0.32,
    "metal": 0.6, "rough": 0.22, "crease": 40,
    "rimColor": "#bcd4ff", "rimGain": 0.5, "rimPow": 4.0,
    "env": 1.0, "envCar": 1.0, "envBlur": 0.045, "stripTop": 1.0, "stripSide": 1.0, "stripLow": 1.3, "key": 0.0, "rim": 0.0,
    "exposure": 0.95,
    "every": 1, "nearCar": 0.18, "sideCut": 0.45, "lineWidth": 0.7, "lineOpacity": 0.6, "lineBase": 0.25,
    "pKnots": [0.02, 0.15, 0.4, 0.65, 0.88, 0.99],
    "cometSpacing": 2.4, "cometCycles": 3, "cometTail": 0.12, "cometWidth": 1.5, "cometGain": 2.4, "cometWhite": 0.2,
    "bloom": 0.4, "bloomRadius": 0.3, "bloomThreshold": 0.9,
    "fov": 28, "camAz": 226, "camSwing": 18, "camEl": 10, "fill": 0.68, "target": [1.6, 0.12, 0.0],
}

# Avion (NASA CRM avec empennage, symétrisé) : même style que la voiture (comètes, échelle, fond, liseré,
# carte de pression), sans sol. Affiché à plat : la scène est tournée de l'incidence du calcul (l'air arrive
# par en dessous). Métal satiné gris clair ; lumière principale de face haute, du côté de la caméra ;
# contre-jour froid ; appoint par en dessous. Caméra au téléobjectif (14°) : trois-quarts avant, 20° du nez, 14° par en dessous ;
# orbite lente qui passe au-dessus (+23° de profil) jusqu'au trois-quarts arrière (35° de la queue, +12°),
# où les spirales se révèlent, puis retour. La distance est recalculée à chaque image : l'avion occupe
# 74 à 76 % de la largeur. Lignes longues (les deux moitiés de chaque ligne recollées) : de 12 m devant le
# nez (8 m devant le bout d'aile pour les lignes du tourbillon) jusqu'à 24 m derrière l'avion, en fondu aux
# deux bouts ; dans le sillage du bout d'aile, seules les lignes qui font au moins un demi-tour autour du
# cœur sont gardées.
LOOK_PLANE = LOOK | {
    "ground": None, "files": {"meta": "plane.json", "body": "plane-body.bin", "lines": "plane-lines.bin"},
    "nearCar": 0, "sideCut": None, "minTurns": 0.5, "joinHalves": True, "level": True,
    "lead": 12, "tipLead": 8, "trail": 24, "fade": 12, "tipFamilies": ["streamLinesTip", "streamLinesCore"],
    "carColor": "#b0b8c2", "metal": 0.3, "rough": 0.45, "clearcoat": 0.05, "clearcoatRough": 0.5,
    "envCar": 1.6, "rimGain": 0.3,
    "key": 1.0, "keyPos": [-50, 60, 40], "rim": 0.3, "rimPos": [70, 15, -40], "under": 0.55, "underPos": [-30, -60, 20],
    "glowX": 1.0, "glowY": 0.5, "bloomThreshold": 0.95,
    "cometSpacing": 24, "cometTail": 0.12, "cometGain": 1.4,
    "fov": 14, "camAz": 95, "camSwing": 60, "camEl": -1, "camElSwing": -13, "camElMid": 24,
    "fill": 0.75, "fillSwing": 0.01, "fitVerts": True, "fitEach": True,
    "target": [36.0, 5.0, 0.0],
    "near": 1.0, "far": 4000, "distGuess": 250,
}
# Par pièce : réglages, nom du WebP (suffixe -3d : badge « 3D interactif » incrusté), méta du calcul, durée de la boucle (s), images par seconde.
# Avion : orbite de 120° en azimut, 9 s pour qu'elle reste lente ; 12 images/s pour rester sous 5 Mo
# (la caméra bouge : chaque image change entièrement).
PIECES = {
    "voiture": (LOOK, "cfd-car-3d.webp", "cfd.json", 6, 15),
    "avion": (LOOK_PLANE, "plane-3d.webp", "plane.json", 9, 12),
}


# Badge « ↻ 3D interactif » incrusté dans le coin bas droit de chaque image, comme le bouton lecture
# d'une vidéo : l'image entière est un lien vers la page interactive. Pastille nuit translucide, liseré
# discret, flèche circulaire vectorielle en orange (sun de la palette nuit), texte IBM Plex Sans SemiBold.
# Mesures en pixels de l'image (1600 de large, affichée sur ~838 : × 0,52).
BADGE = {"text": "3D interactif", "size": 25, "h": 50, "pad": 20, "gap": 11, "icon": 22, "margin": 26,
         "fill": (3, 5, 10, 178), "edge": (143, 154, 173, 120), "ink": (232, 236, 242, 255), "sun": (245, 154, 74, 255)}


BADGE_ALT = " Un badge « ↻ 3D interactif », dans le coin bas droit, invite à ouvrir la page où l'on fait tourner le modèle."


def badge_layer(width: int, height: int, ss: int = 4) -> Image.Image:
    """Calque RGBA de la taille de l'image, avec le badge dans le coin bas droit (dessiné × ss puis réduit)."""
    b = BADGE
    font = ImageFont.truetype(str(ROOT / "generator" / "fonts" / "IBMPlexSans-SemiBold.ttf"), b["size"] * ss)
    tw = font.getlength(b["text"])
    h, pad, gap, ic = b["h"] * ss, b["pad"] * ss, b["gap"] * ss, b["icon"] * ss
    w = int(pad + ic + gap + tw + pad)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=b["fill"], outline=b["edge"], width=ss)
    # flèche circulaire (↻) : arc de 300°, pointe au bout, sens horaire
    cx, cy, r, lw = pad + ic / 2, h / 2, ic / 2 - ss, int(2.6 * ss)
    d.arc((cx - r, cy - r, cx + r, cy + r), start=-60, end=230, fill=b["sun"], width=lw)
    import math
    a = math.radians(-60)
    tip = (cx + r * math.cos(a), cy + r * math.sin(a))
    k = 7 * ss
    d.polygon([(tip[0] + k * 0.95, tip[1] + k * 0.05), (tip[0] - k * 0.35, tip[1] - k * 0.85),
               (tip[0] - k * 0.25, tip[1] + k * 0.75)], fill=b["sun"])
    asc, desc = font.getmetrics()
    d.text((pad + ic + gap, (h - (asc - desc * 0.15)) / 2 - desc * 0.42), b["text"], font=font, fill=b["ink"])
    im = im.resize((w // ss, h // ss), Image.LANCZOS)
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    layer.paste(im, (width - im.width - b["margin"], height - im.height - b["margin"]))
    return layer


def serve(data: Path):
    def handler(route):
        rel = route.request.url.removeprefix(HOST).split("?")[0]
        base = SCENE
        if rel.startswith("data/"):
            base, rel = data, rel.removeprefix("data/")
        path = (base / rel).resolve()
        if base.resolve() not in path.parents or not path.is_file():
            return route.fulfill(status=404, body="")
        ctype = "text/javascript" if path.suffix == ".js" else (mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        route.fulfill(status=200, body=path.read_bytes(), headers={"content-type": ctype})
    return handler


def vortex_turns(data: Path, files: dict) -> tuple[list[int], list[float]]:
    """Avion : pour chaque ligne qui traverse le sillage du bout d'aile, nombre de tours autour du cœur.

    Le cœur est estimé tranche par tranche (pas de 2 m en x) comme la médiane des points de ces lignes,
    en |y| (les deux moitiés symétriques comptent ensemble). Renvoie (indices des lignes, tours).
    """
    import numpy as np

    meta = json.loads((data / files["meta"]).read_text())
    lm, n, off = meta["case"]["landmarks"], meta["lines"]["points"], meta["lines"]["offsets"]
    P = np.fromfile(data / files["lines"], np.float32, n * 3).reshape(-1, 3).astype(float)
    P[:, 1] = np.abs(P[:, 1])
    b, xt = lm["semispan"], lm["tip_te"][0]
    lines = [P[off[i]:off[i + 1]] for i in range(len(off) - 1)]
    in_wake = lambda p: (p[:, 0] > xt) & (p[:, 1] > b - 4) & (p[:, 1] < b + 2)
    tip = [i for i, p in enumerate(lines) if in_wake(p).sum() > 50]
    xs = np.arange(xt + 1, xt + 36, 2.0)
    pts = np.concatenate([lines[i] for i in tip])
    core = np.array([np.median(pts[np.abs(pts[:, 0] - x) < 0.5][:, 1:], axis=0) for x in xs])
    turns = []
    for i in tip:
        q = lines[i][(lines[i][:, 0] > xs[0]) & (lines[i][:, 0] < xs[-1])]
        if len(q) < 10:
            turns.append(0.0)
            continue
        cy, cz = np.interp(q[:, 0], xs, core[:, 0]), np.interp(q[:, 0], xs, core[:, 1])
        a = np.unwrap(np.arctan2(q[:, 2] - cz, q[:, 1] - cy))
        turns.append(float(abs(a[-1] - a[0]) / (2 * np.pi)))
    return tip, turns


def render(data: Path, look: dict, times: list[float], width: int, height: int, scale: int) -> list[Image.Image]:
    opts = look | {"width": width, "height": height, "scale": scale}
    if look.get("minTurns"):                  # avion : lignes du bout d'aile qui ne s'enroulent pas, masquées
        tip, turns = vortex_turns(data, look["files"])
        opts["hideLines"] = [i for i, t in zip(tip, turns) if t < look["minTurns"]]
        print(f"  tourbillon : {len(tip)} lignes dans le sillage du bout d'aile, {len(tip) - len(opts['hideLines'])} "
              f"gardées (≥ {look['minTurns']} tour) ; tours : max {max(turns):.1f}")
    out = []
    overlay = badge_layer(width, height) if look.get("badge", True) else None
    t0 = time.perf_counter()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist",
                                          "--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": width, "height": height})
        page.on("console", lambda m: m.type in ("error", "warning") and print("  [page]", m.text))
        page.on("pageerror", lambda e: print("  [page error]", e))
        page.route(HOST + "**", serve(data))
        page.goto(HOST + "scene.html")
        page.wait_for_function("window.ready === true")
        info = page.evaluate("o => window.setup(o)", opts)
        print(f"  scène : {info['kept']}/{info['total']} lignes gardées ({info.get('joined') or 0} moitiés recollées), {info['lines']} segments, {info['verts']} sommets ; "
              f"vitesses aux percentiles {look['pKnots']} = {[round(x, 3) for x in info['q']]} ; "
              f"distance {info['dist']:.2f} m, largeur {[round(x, 2) for x in info['fill']]} ; WebGL :",
              page.evaluate("""() => { const g = document.createElement('canvas').getContext('webgl2');
                const e = g.getExtension('WEBGL_debug_renderer_info'); return e ? g.getParameter(e.UNMASKED_RENDERER_WEBGL) : '?'; }"""))
        if look.get("fitEach"):              # avion : cadre aux quatre instants de la planche
            for u in (0, 0.25, 0.5, 0.75):
                bx = page.evaluate("u => window.bounds(u)", u)
                fmt = lambda b: "x %+.2f…%+.2f y %+.2f…%+.2f" % tuple(b)
                print(f"  u={u:.2f} az {bx['view'][0]:.0f}° él {bx['view'][2]:+.0f}° : avion {fmt(bx['body'])} ; tourbillons {fmt(bx['vortex'])}")
        for k, u in enumerate(times):
            url = page.evaluate("u => window.renderFrame(u)", u)
            im = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).convert("RGB")
            im = im.resize((width, height), Image.LANCZOS)              # une image à la fois en mémoire de rendu
            if overlay is not None:
                im = Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")
            out.append(im)
            if k % 24 == 0:
                print(f"  image {k + 1}/{len(times)}  {time.perf_counter() - t0:.0f} s", flush=True)
        browser.close()
    return out


def durations(n: int, fps: int) -> list[int]:
    return [round((i + 1) * 1000 / fps) - round(i * 1000 / fps) for i in range(n)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--piece", choices=PIECES, default="voiture")
    ap.add_argument("--data", type=Path, required=True, help="dossier du calcul exporté (méta JSON, surface, lignes)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seconds", type=float, help="durée de la boucle (par défaut : celle de la pièce)")
    ap.add_argument("--fps", type=int, help="images par seconde (par défaut : celles de la pièce)")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=600)
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--quality", type=int, default=42)
    ap.add_argument("--still", type=float, nargs="*", help="images fixes à ces instants u (essai), pas de WebP")
    ap.add_argument("--set", nargs="*", default=[], help="réglages : clé=valeur (JSON)")
    ap.add_argument("--summary", type=Path, help="écrit aussi le résumé du README (data/cfd.json)")
    args = ap.parse_args()

    base, webp_name, meta_name, seconds, fps = PIECES[args.piece]
    args.seconds, args.fps = args.seconds or seconds, args.fps or fps
    look = dict(base)
    for kv in args.set:
        k, v = kv.split("=", 1)
        look[k] = json.loads(v) if v[:1] in "[{-0123456789.tf" else v
    args.out.mkdir(parents=True, exist_ok=True)
    if args.still is not None:
        for u, im in zip(args.still, render(args.data, look, args.still, args.width, args.height, args.scale)):
            im.save(args.out / f"still-{u:.2f}.png")
        return
    n = round(args.seconds * args.fps)
    t0 = time.perf_counter()
    ims = render(args.data, look, [k / n for k in range(n)], args.width, args.height, args.scale)
    t_render = time.perf_counter() - t0
    path = args.out / webp_name
    for q in (args.quality, 40, 37, 34, 30):
        ims[0].save(path, save_all=True, append_images=ims[1:], duration=durations(n, args.fps), loop=0,
                    quality=q, method=4)
        if path.stat().st_size <= 4.9e6:
            break
        print(f"WebP {path.stat().st_size / 1e6:.2f} Mo à la qualité {q} : plus compressé")
    meta_p = args.data / meta_name
    meta = json.loads(meta_p.read_text()) if meta_p.exists() else {}
    meta["render"] = {"frames": n, "fps": args.fps, "seconds": args.seconds, "webp_bytes": path.stat().st_size,
                      "webp_quality": q, "render_seconds": round(t_render, 1), "look": look}
    (args.out / meta_name).write_text(json.dumps(meta))
    print(f"{path}  {path.stat().st_size / 1e6:.2f} Mo (qualité {q}) ; rendu {t_render:.0f} s")
    if args.summary and meta.get("coeffs"):
        (write_summary if args.piece == "voiture" else write_summary_plane)(meta, args.summary)


def write_summary(meta: dict, path: Path) -> None:
    """Résumé pour le README (data/cfd.json sur main) : sans les tableaux de positions."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    c, case = meta["coeffs"], meta["case"]
    cx = c["cd"]
    fr = lambda x, n: f"{x:.{n}f}".replace(".", ",")
    s = {
        "date": datetime.now(ZoneInfo("Europe/Paris")).date().isoformat(),
        "geometry": meta["geometry"], "u_inf_kmh": round(case["u_inf"] * 3.6, 1),
        "reynolds_length": round(case["reynolds_l"]), "cells_half_model": meta["cells_half_model"],
        "iterations": c["iterations"], "cx": round(cx, 4), "cx_std_last": round(c["cd_std_last"], 4),
        "cz": round(c["cl"], 4), "cx_ref_drivaerml": case["cd_ref_drivaerml"],
        "cx_gap_pct": round((cx - case["cd_ref_drivaerml"]) / case["cd_ref_drivaerml"] * 100, 1),
        "mesh_seconds": meta.get("run", {}).get("mesh_seconds"), "solve_seconds": meta.get("run", {}).get("solve_seconds"),
        "lines_total": meta["lines"]["count"], "webp_bytes": meta["render"]["webp_bytes"],
        "loop_seconds": meta["render"]["seconds"], "fps": meta["render"]["fps"],
    }
    s["alt"] = (f"Calcul OpenFOAM de l'écoulement autour d'une voiture DrivAer à 100 km/h : lignes de courant "
                f"colorées par la vitesse, du bleu (air ralenti, sillage) au rouge (air accéléré), parcourues de traînées "
                f"lumineuses qui filent à la vitesse locale de l'air ; carrosserie graphite, rouge-orangé à l'avant où "
                f"l'air la frappe, vue en orbite lente ; Cx calculé {fr(cx, 3)}." + BADGE_ALT)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{path} : Cx {fr(cx, 3)}")



def write_summary_plane(meta: dict, path: Path) -> None:
    """Résumé de l'avion pour le README (data/plane.json sur main) : sans les tableaux."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    c, case = meta["coeffs"], meta["case"]
    fr = lambda x, n: f"{x:.{n}f}".replace(".", ",")
    s = {
        "date": datetime.now(ZoneInfo("Europe/Paris")).date().isoformat(),
        "geometry": meta["geometry"], "u_inf_ms": case["u_inf"], "u_inf_kmh": round(case["u_inf"] * 3.6),
        "alpha_deg": case["alpha_deg"], "reynolds_cref": round(case["reynolds_c"]),
        "cells_half_model": meta["cells_half_model"], "iterations": c["iterations"],
        "cz": round(c["cl"], 4), "cx": round(c["cd"], 4), "cx_std_last": round(c["cd_std_last"], 4),
        "mesh_seconds": meta.get("run", {}).get("mesh_seconds"), "solve_seconds": meta.get("run", {}).get("solve_seconds"),
        "lines_total": meta["lines"]["count"], "webp_bytes": meta["render"]["webp_bytes"],
        "loop_seconds": meta["render"]["seconds"], "fps": meta["render"]["fps"],
    }
    s["alt"] = (f"Calcul OpenFOAM de l'écoulement autour d'un avion de ligne de recherche (NASA Common Research "
                f"Model : aile, fuselage et empennage horizontal) au décollage, {s['u_inf_kmh']} km/h, incidence "
                f"{fr(case['alpha_deg'], 0)}° : l'avion gris métal est vu de trois-quarts avant, par en dessous, puis la "
                f"caméra tourne lentement vers l'arrière ; les lignes de courant glissent sur l'aile et le fuselage, "
                f"s'enroulent en spirale derrière chaque bout d'aile (tourbillons marginaux) et filent loin derrière, "
                f"colorées du bleu (air lent) au rouge (air rapide) et parcourues de traînées lumineuses à la vitesse "
                f"locale de l'air ; Cz calculé {fr(c['cl'], 2)}, Cx {fr(c['cd'], 3)}." + BADGE_ALT)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{path} : Cz {fr(c['cl'], 2)}, Cx {fr(c['cd'], 3)}")


if __name__ == "__main__":
    main()
