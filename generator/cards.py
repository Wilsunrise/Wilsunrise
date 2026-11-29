"""Cartes du profil (feuilles 02 à 04), en versions claire et sombre.

Lit data/github.json (agrégats seulement) et écrit dans assets/ :
- card-now-{light,dark}.svg       « En ce moment » : langages des 30 derniers jours
- card-timeline-{light,dark}.svg  « Périodes » : frise mois par mois depuis le premier commit
- card-rhythm-{light,dark}.svg    « Rythme » : heures et jours de la semaine (heure de Paris)

Rendu : SVG contenant un foreignObject (HTML/CSS), 840 de large. Polices IBM Plex
en sous-ensemble WOFF2 inline. Animation courte au chargement (< 2 s), puis fixe ;
avec prefers-reduced-motion, l'état final est affiché directement.

Usage : python generator/cards.py
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ASSETS, MONTHS_FR, PALETTE, ROOT, esc, fonts_for, fr_number, lang_color, sheet_no  # noqa: E402

DATA = ROOT / "data" / "github.json"
W = 840

BASE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
.card{width:840px;height:100%;background:var(--bg);border:1px solid var(--line);border-radius:6px;
  padding:28px 42px 24px;color:var(--ink);font-family:'Plex Sans',system-ui,sans-serif;position:relative}
.head{display:flex;justify-content:space-between;font:13px/1 'Plex Mono',ui-monospace,monospace;color:var(--muted)}
.cart{color:var(--sun_text);letter-spacing:1.5px}
.title{font:600 32px/1.1 'Plex Sans SB',system-ui,sans-serif;letter-spacing:-.3px;margin-top:18px}
.sub{font:18px/1.3 'Plex Sans',system-ui,sans-serif;color:var(--muted);margin-top:6px}
.mono{font-family:'Plex Mono',ui-monospace,monospace}
"""

ANIM_WRAP = "@media (prefers-reduced-motion:no-preference){%s}"

def css_vars(mode: str) -> str:
    return ".card{" + "".join(f"--{k}:{v};" for k, v in PALETTE[mode].items()) + "}"


def svg(title: str, height: int, fonts: str, css: str, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" width="{W}" '
        f'height="{height}" role="img" aria-labelledby="t">\n'
        f'<title id="t">{esc(title)}</title>\n'
        f"<style>{fonts}{css}</style>\n"
        f'<foreignObject x="0" y="0" width="{W}" height="{height}">'
        f'<div xmlns="http://www.w3.org/1999/xhtml" class="card">{body}</div>'
        "</foreignObject>\n</svg>\n"
    )


def short_date(iso: str, year: bool = False) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%d.%m.%Y}" if year else f"{d:%d.%m}"


# --------------------------------------------------------------------------- 02 · En ce moment

NOW_CSS = """
.chart{position:relative;margin:26px 0 0 170px;width:520px}
.grid{position:absolute;top:-8px;bottom:-6px;width:1px;
  background:repeating-linear-gradient(to bottom,var(--line) 0 2px,transparent 2px 8px)}
.datum{position:absolute;top:-8px;bottom:-6px;left:0;width:1.5px;background:var(--ink)}
.row{position:relative;height:58px}
.lang{position:absolute;left:-170px;top:-1px;width:150px;font-size:22px;line-height:1}
.bar{position:absolute;left:0;top:0;height:16px;border-radius:0 2px 2px 0;transform-origin:left center}
.cote{position:absolute;left:0;top:26px;height:9px;border-left:1px solid var(--muted);border-right:1px solid var(--muted)}
.cote::after{content:'';position:absolute;left:0;right:0;top:4px;border-top:1px solid var(--muted)}
.val{position:absolute;top:-2px;font:18px/1 'Plex Mono',ui-monospace,monospace;color:var(--ink);white-space:nowrap}
.val small{font-size:15px;color:var(--muted)}
.axis{position:relative;margin-left:170px;width:520px;height:16px;margin-top:2px;
  font:13px/1 'Plex Mono',ui-monospace,monospace;color:var(--muted)}
.axis span{position:absolute;transform:translateX(-50%);white-space:nowrap}
"""

NOW_ANIM = """
.bar{animation:grow 1.1s cubic-bezier(.2,.7,.3,1) both}
.cote,.val{animation:fade .5s ease-out both}
@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@keyframes fade{from{opacity:0}to{opacity:1}}
"""

def now_rows(recent: dict) -> list[dict]:
    """Langages à couleur fixe (lang_color), puis « Autres » regroupé en muted
    (DESIGN.md, règle des 3 couleurs)."""
    langs = [lang for lang in recent["languages"] if lang["share"] >= 0.0005]
    rows = [{"label": lang["language"], "share": lang["share"], "color": lang_color(lang["language"]), "note": ""}
            for lang in langs if lang_color(lang["language"]) != "muted"]
    rest = [lang for lang in langs if lang_color(lang["language"]) == "muted"]
    if rest:
        rows.append({"label": "Autres", "share": sum(lang["share"] for lang in rest), "color": "muted",
                     "note": ", ".join("non reconnu" if lang["language"] == "Autre" else lang["language"] for lang in rest)})
    return rows


def card_now(data: dict, mode: str) -> str:
    r = data["recent"]
    rows = now_rows(r)
    cart = f"WILSUNRISE / {sheet_no('card-now')}"
    meta = (f"{r['window_days']} JOURS · {short_date(r['from'])} → {short_date(r['to'], True)}"
            f" · {r['commits']} COMMITS")
    title = "En ce moment"
    sub = f"Langages de mes commits sur les {r['window_days']} derniers jours."

    html = [f'<div class="head"><span class="cart">{cart}</span><span>{esc(meta)}</span></div>',
            f'<div class="title">{title}</div><div class="sub">{esc(sub)}</div>',
            '<div class="chart">']
    html += [f'<i class="grid" style="left:{p}%"></i>' for p in (25, 50, 75, 100)]
    html.append('<i class="datum"></i>')
    for i, row in enumerate(rows):
        pct = row["share"] * 100
        delay_bar, delay_txt = 0.12 * i, 1.0 + 0.12 * i
        note = f' <small>· {esc(row["note"])}</small>' if row["note"] else ""
        html.append(
            f'<div class="row"><span class="lang">{esc(row["label"])}</span>'
            f'<i class="bar" style="width:{pct:.2f}%;background:var(--{row["color"]});animation-delay:{delay_bar:.2f}s"></i>'
            f'<i class="cote" style="width:{pct:.2f}%;animation-delay:{delay_txt:.2f}s"></i>'
            f'<span class="val" style="left:calc({pct:.2f}% + 14px);animation-delay:{delay_txt:.2f}s">'
            f'{fr_number(pct)} %{note}</span></div>'
        )
    html.append("</div>")
    html.append('<div class="axis">' + "".join(
        f'<span style="left:{p}%">{p}{" %" if p == 100 else ""}</span>' for p in (0, 25, 50, 75, 100)) + "</div>")

    height = 28 + 13 + 18 + 35 + 6 + 23 + 26 + 58 * len(rows) + 2 + 16 + 24 + 8
    alt = (f"En ce moment, langages de mes commits sur {r['window_days']} jours : "
           + ", ".join(f"{row['label']} {fr_number(row['share'] * 100)} %" for row in rows) + ".")
    fonts = fonts_for(
        sans_sb=title,
        sans=sub + "".join(row["label"] for row in rows),
        mono=cart + meta + " %,·" + "".join(row["note"] for row in rows),
    )
    css = css_vars(mode) + BASE_CSS + NOW_CSS + ANIM_WRAP % NOW_ANIM
    return svg(alt, height, fonts, css, "".join(html))


# --------------------------------------------------------------------------- commun aux cartes 03 et 04

HEAD_H = 123   # padding haut 28 + cartouche 13 + titre 18+35 + sous-titre 6+23
FOOT_H = 24    # padding bas
CW = W - 2 * 42  # largeur utile
MONO_W = 0.6   # chasse de Plex Mono, en em

COMMON_CSS = """
.plot{position:relative;width:756px}
.plot i,.plot b,.plot span{position:absolute;display:block}
.legend{display:flex;gap:20px;align-items:center;font:16px/1 'Plex Mono',ui-monospace,monospace;color:var(--muted)}
.legend span{display:flex;align-items:center;gap:7px;white-space:nowrap}
.sw{display:inline-block;width:12px;height:12px;border-radius:2px}
"""


def head(cart: str, meta: str, title: str, sub: str) -> str:
    return (f'<div class="head"><span class="cart">{cart}</span><span>{esc(meta)}</span></div>'
            f'<div class="title">{esc(title)}</div><div class="sub">{esc(sub)}</div>')


def month_label(key: str, long: bool = False) -> str:
    y, m = int(key[:4]), int(key[5:])
    return f"{MONTHS_FR[m - 1]} {y}"


# --------------------------------------------------------------------------- 03 · Périodes

TL_LANE = 26        # hauteur d'une ligne d'annotations
TL_LANES = 2
TL_BARS = 96        # hauteur maximale d'une barre
TL_EMPTY_W = 5      # largeur d'un mois sans commit
TL_GAP = 2
TL_MAX_W = 64

TL_CSS = """
.plot{margin-top:20px}
.col{bottom:0;overflow:hidden}
.col b{left:0;right:0;top:0;bottom:0;border-radius:2px 2px 0 0}
.empty{bottom:0;width:1px;height:7px;background:var(--muted)}
.horizon{left:-42px;right:-42px;height:1.5px;background:var(--horizon)}
.lead{width:1px;background:repeating-linear-gradient(to bottom,var(--line) 0 2px,transparent 2px 6px)}
.note{font:16px/1 'Plex Mono',ui-monospace,monospace;color:var(--muted);white-space:nowrap}
.note strong{font-weight:400;color:var(--ink)}
.tick{width:1px;height:6px;background:var(--muted)}
.year{font:16px/1 'Plex Mono',ui-monospace,monospace;color:var(--muted);white-space:nowrap}
.legend{margin-top:16px}
"""

TL_ANIM = """
.col b{animation:rise .8s cubic-bezier(.2,.7,.3,1) both}
@keyframes rise{from{transform:translateY(100%)}to{transform:translateY(0)}}
"""

def timeline_layout(months: list[dict]) -> tuple[list[tuple[float, float]], float]:
    """(x, largeur) de chaque mois : les mois vides restent visibles mais compacts."""
    n = len(months)
    active = sum(1 for m in months if m["commits"])
    free = CW - (n - 1) * TL_GAP - (n - active) * TL_EMPTY_W
    aw = min(TL_MAX_W, free / active) if active else TL_EMPTY_W
    out, x = [], 0.0
    for m in months:
        w = aw if m["commits"] else TL_EMPTY_W
        out.append((x, w))
        x += w + TL_GAP
    return out, x - TL_GAP


def periods(months: list[dict]) -> list[dict]:
    """Suites de mois consécutifs ayant le même langage dominant."""
    out: list[dict] = []
    for i, m in enumerate(months):
        if not m["commits"]:
            continue
        prev = out[-1] if out else None
        if prev and prev["end"] == i - 1 and prev["lang"] == m["dominant"]:
            prev["end"] = i
            prev["commits"] += m["commits"]
        else:
            out.append({"start": i, "end": i, "lang": m["dominant"], "commits": m["commits"]})
    return out


def place_notes(items: list[dict], lanes: int, width: float, px: int) -> list[dict]:
    """Place les annotations sans chevauchement, les plus grosses périodes d'abord."""
    taken: list[list[tuple[float, float]]] = [[] for _ in range(lanes)]
    placed = []
    for it in sorted(items, key=lambda it: -it["commits"]):
        tw = len(it["text"]) * px * MONO_W
        x0 = it["x"] if it["x"] + tw <= width else it["x2"] - tw  # aligné à droite près du bord
        x0 = max(0.0, x0)
        span = (x0 - 10, x0 + tw + 10)
        for lane in range(lanes):
            if all(span[1] <= a or span[0] >= b for a, b in taken[lane]):
                taken[lane].append(span)
                placed.append({**it, "lane": lane, "left": x0})
                break
    return placed


def card_timeline(data: dict, mode: str) -> str:
    months = data["months"]
    total = sum(m["commits"] for m in months)
    weight: dict[str, int] = {}
    for m in months:
        if m["dominant"]:
            weight[m["dominant"]] = weight.get(m["dominant"], 0) + m["commits"]
    ranked = sorted(weight, key=lambda k: (-weight[k], k))
    peak = max((m["commits"] for m in months), default=1) or 1

    cart = f"WILSUNRISE / {sheet_no('card-timeline')}"
    meta = (f"{month_label(months[0]['month'])} → {month_label(months[-1]['month'])} · "
            f"{len(months)} MOIS · {total} COMMITS").upper()
    title = "Périodes"
    sub = "Mes commits mois par mois depuis le premier ; la couleur donne le langage dominant."

    layout, _ = timeline_layout(months)
    base = TL_LANES * TL_LANE + TL_BARS  # y de l'horizon dans .plot
    html = [head(cart, meta, title, sub)]
    plot_h = base + 2 + 30
    html.append(f'<div class="plot" style="height:{plot_h}px">')

    # annotations « mars 2026 · Python »
    items = []
    for p in periods(months):
        x, _w = layout[p["start"]]
        x2 = layout[p["end"]][0] + layout[p["end"]][1]
        text = f"{month_label(months[p['start']]['month'])} · {p['lang']}"
        items.append({"x": x, "x2": x2, "text": text, "commits": p["commits"], "start": p["start"]})
    notes = place_notes(items, TL_LANES, CW, 16)
    for n in notes:
        top = n["lane"] * TL_LANE
        col_x, col_w = layout[n["start"]]
        bar_top = base - max(3, round(TL_BARS * months[n["start"]]["commits"] / peak))
        lead_x = col_x + col_w / 2
        lead_top = top + 20
        if bar_top - 4 > lead_top:
            html.append(f'<i class="lead" style="left:{lead_x:.1f}px;top:{lead_top}px;'
                        f'height:{bar_top - 4 - lead_top}px"></i>')
        month_txt, lang_txt = n["text"].split(" · ")
        html.append(f'<span class="note" style="left:{n["left"]:.1f}px;top:{top}px">'
                    f'{esc(month_txt)} · <strong>{esc(lang_txt)}</strong></span>')

    # colonnes
    for k, (m, (x, w)) in enumerate(zip(months, layout)):
        if m["commits"]:
            h = max(3, round(TL_BARS * m["commits"] / peak))
            html.append(f'<i class="col" style="left:{x:.1f}px;width:{w:.1f}px;height:{h}px;top:{base - h}px">'
                        f'<b style="background:var(--{lang_color(m["dominant"])});animation-delay:{0.9 * k / max(1, len(months) - 1):.2f}s"></b></i>')
        else:
            html.append(f'<i class="empty" style="left:{x + w / 2 - 0.5:.1f}px;top:{base - 7}px"></i>')
    html.append(f'<i class="horizon" style="top:{base}px"></i>')

    # années, sous l'horizon
    last_right = -1e9
    for i, (m, (x, _w)) in enumerate(zip(months, layout)):
        first_jan = next((j for j, mm in enumerate(months) if mm["month"].endswith("-01")), None)
        lone_start = i == 0 and (first_jan is None or layout[first_jan][0] > 60)
        if lone_start or m["month"].endswith("-01"):
            label = m["month"][:4]
            if x < last_right + 8:
                continue
            html.append(f'<i class="tick" style="left:{x:.1f}px;top:{base + 2}px"></i>')
            html.append(f'<span class="year" style="left:{x:.1f}px;top:{base + 12}px">{label}</span>')
            last_right = x + len(label) * 16 * MONO_W
    html.append("</div>")

    # légende
    legend = []
    for lang in (lang for lang in ranked if lang_color(lang) != "muted"):
        legend.append(f'<span><i class="sw" style="background:var(--{lang_color(lang)})"></i>{esc(lang)}</span>')
    others = [lang for lang in ranked if lang_color(lang) == "muted"]
    if others:
        label = others[0] if len(others) == 1 else "Autres"
        legend.append(f'<span><i class="sw" style="background:var(--muted)"></i>{esc(label)}</span>')
    legend.append(f'<span>barre max : {peak}</span>')
    legend.append('<span><i class="sw" style="width:1px;height:7px;background:var(--muted);border-radius:0"></i>'
                  "mois vide</span>")
    html.append('<div class="legend">' + "".join(legend) + "</div>")

    height = HEAD_H + 20 + plot_h + 16 + 16 + FOOT_H + 8
    busiest = max(months, key=lambda m: m["commits"])
    alt = (f"Périodes : {total} commits répartis sur {len(months)} mois depuis "
           f"{month_label(months[0]['month'])}, dont "
           f"{sum(1 for m in months if m['commits'])} mois actifs. Mois le plus chargé : "
           f"{month_label(busiest['month'])}, {busiest['commits']} commits, surtout en {busiest['dominant']}. "
           + "Périodes : " + " ; ".join(it["text"] for it in sorted(items, key=lambda it: it["start"])) + ".")
    mono_text = (cart + meta + "".join(n["text"] for n in notes) + "".join(m["month"][:4] for m in months)
                 + "".join(ranked) + f"Autres barre max : {peak} mois vide")
    fonts = fonts_for(sans_sb=title, sans=sub, mono=mono_text)
    horizon = "ink" if mode == "light" else "sun"
    css = (css_vars(mode) + f".card{{--horizon:var(--{horizon})}}" + BASE_CSS + COMMON_CSS + TL_CSS
           + ANIM_WRAP % TL_ANIM)
    return svg(alt, height, fonts, css, "".join(html))


# --------------------------------------------------------------------------- 04 · Rythme

RH_LABEL_W = 56
RH_TOTAL_W = 60
RH_CELL_H = 20
RH_ROW_GAP = 4
RH_COL_GAP = 2
DAYS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
LEVELS = (0.3, 0.55, 0.78, 1.0)

RH_CSS = """
.plot{margin-top:24px}
.day{left:0;width:50px;font:16px/20px 'Plex Mono',ui-monospace,monospace;color:var(--muted)}
.cell{height:20px;border-radius:2px;background:var(--sun)}
.cell i,.sw i{position:absolute;inset:0;border:1px solid var(--sun);border-radius:2px}
.zero{height:20px;border-radius:2px;border:1px solid var(--line);background:transparent}
.tot{font:16px/20px 'Plex Mono',ui-monospace,monospace;color:var(--ink);text-align:right;width:44px}
.hour{font:16px/1 'Plex Mono',ui-monospace,monospace;color:var(--muted);transform:translateX(-50%);white-space:nowrap}
.tick{width:1px;height:6px;background:var(--muted)}
.horizon{left:-42px;right:-42px;height:1.5px;background:var(--horizon)}
.sunmark{width:0;height:0;border-left:5px solid transparent;border-right:5px solid transparent;
  border-bottom:7px solid var(--sun);transform:translateX(-5px)}
.sunlbl{font:16px/1 'Plex Mono',ui-monospace,monospace;color:var(--sun_text);white-space:nowrap}
.legend{margin-top:14px}
"""

RH_ANIM = """
.cell{animation:fade .5s ease-out both}
@keyframes fade{from{opacity:0}}
"""

def level(v: int, peak: int) -> float:
    if not v:
        return 0.0
    r = v / peak
    for i, bound in enumerate((0.25, 0.5, 0.75)):
        if r <= bound:
            return LEVELS[i]
    return LEVELS[-1]


def sun_times(day: date) -> tuple[str, str]:
    from zoneinfo import ZoneInfo

    from astral import Observer
    from astral.sun import sunrise, sunset

    tz, obs = ZoneInfo("Europe/Paris"), Observer(latitude=43.44, longitude=-1.55)
    return (sunrise(obs, date=day, tzinfo=tz).strftime("%H:%M"),
            sunset(obs, date=day, tzinfo=tz).strftime("%H:%M"))


def card_rhythm(data: dict, mode: str) -> str:
    rh = data["rhythm"]
    matrix = rh["matrix"]
    total = sum(rh["by_weekday"])
    peak = max((v for row in matrix for v in row), default=1) or 1
    rise, sset = sun_times(date.fromisoformat(data["as_of"]))

    cart = f"WILSUNRISE / {sheet_no('card-rhythm')}"
    meta = f"HEURE DE PARIS · SOLEIL À BIDART · {total} COMMITS"
    title = "Rythme"
    first = month_label(data["first_commit_month"])
    sub = f"Mes commits par jour de la semaine et par heure, depuis {first}."

    def tint(lv: float) -> str:
        """Teinte opaque : `sun` mélangé au fond (au lieu d'une opacité, pour garder
        un liseré `sun` plein autour de chaque case, même la plus claire)."""
        fg, bg = PALETTE[mode]["sun"], PALETTE[mode]["bg"]
        ch = [round(lv * int(fg[i:i + 2], 16) + (1 - lv) * int(bg[i:i + 2], 16)) for i in (1, 3, 5)]
        return "#" + "".join(f"{v:02X}" for v in ch)

    cell_w = (CW - RH_LABEL_W - RH_TOTAL_W - 23 * RH_COL_GAP) / 24
    gx = RH_LABEL_W
    grid_h = 7 * RH_CELL_H + 6 * RH_ROW_GAP
    base = grid_h + 10           # horizon sous la grille
    plot_h = base + 2 + 30 + 20  # heures, puis lever/coucher

    def hx(hour: float) -> float:
        return gx + hour * (cell_w + RH_COL_GAP) - (RH_COL_GAP / 2 if 0 < hour < 24 else 0)

    html = [head(cart, meta, title, sub), f'<div class="plot" style="height:{plot_h}px">']
    for d in range(7):
        y = d * (RH_CELL_H + RH_ROW_GAP)
        html.append(f'<span class="day" style="top:{y}px">{rh["weekdays"][d]}</span>')
        for h in range(24):
            x = gx + h * (cell_w + RH_COL_GAP)
            lv = level(matrix[d][h], peak)
            if lv:
                html.append(f'<i class="cell" style="left:{x:.1f}px;top:{y}px;width:{cell_w:.1f}px;'
                            f'background:{tint(lv)};animation-delay:{0.04 * h + 0.02 * d:.2f}s"><i></i></i>')
            else:
                html.append(f'<i class="zero" style="left:{x:.1f}px;top:{y}px;width:{cell_w:.1f}px"></i>')
        html.append(f'<span class="tot" style="left:{CW - 44}px;top:{y}px">{rh["by_weekday"][d]}</span>')
    html.append(f'<i class="horizon" style="top:{base}px"></i>')
    for hour in (0, 6, 12, 18, 24):
        x = hx(hour)
        html.append(f'<i class="tick" style="left:{x:.1f}px;top:{base + 2}px"></i>')
        html.append(f'<span class="hour" style="left:{x:.1f}px;top:{base + 12}px">{hour} h</span>')

    def minutes(t: str) -> float:
        hh, mm = t.split(":")
        return int(hh) + int(mm) / 60

    y_sun = base + 34
    for t, lbl in ((rise, f"lever {rise}"), (sset, f"coucher {sset}")):
        x = hx(minutes(t))
        html.append(f'<i class="sunmark" style="left:{x:.1f}px;top:{y_sun}px"></i>')
        html.append(f'<span class="sunlbl" style="left:{x + 9:.1f}px;top:{y_sun - 4}px">{lbl}</span>')
    html.append("</div>")

    legend = ['<span>moins</span>']
    legend.append('<span>' + "".join(
        f'<i class="sw" style="position:relative;background:{tint(lv)}"><i></i></i>' for lv in LEVELS) + "</span>")
    legend.append(f"<span>plus · case pleine : {peak} commits</span>")
    legend.append(f"<span>soleil du {short_date(data['as_of'], True)}</span>")
    html.append('<div class="legend">' + "".join(legend) + "</div>")

    height = HEAD_H + 24 + plot_h + 14 + 16 + FOOT_H + 8
    busiest_day = max(range(7), key=lambda d: rh["by_weekday"][d])
    alt = (f"Rythme, heure de Paris : grille des jours et des heures de mes {total} commits depuis {first}. "
           f"Jour le plus actif : {DAYS_FR[busiest_day]} ({rh['by_weekday'][busiest_day]} commits).")
    mono_text = (cart + meta + "".join(rh["weekdays"]) + " h" + f"lever {rise}coucher {sset}"
                 + f"moinsplus · case pleine : {peak} commits"
                 + f"soleil du {short_date(data['as_of'], True)}")
    fonts = fonts_for(sans_sb=title, sans=sub, mono=mono_text)
    horizon = "ink" if mode == "light" else "sun"
    css = (css_vars(mode) + f".card{{--horizon:var(--{horizon})}}" + BASE_CSS + COMMON_CSS + RH_CSS
           + ANIM_WRAP % RH_ANIM)
    return svg(alt, height, fonts, css, "".join(html))


# --------------------------------------------------------------------------- main

CARDS = {"now": card_now, "timeline": card_timeline, "rhythm": card_rhythm}


def main() -> None:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    ASSETS.mkdir(exist_ok=True)
    for name, fn in CARDS.items():
        for mode in PALETTE:
            path = ASSETS / f"card-{name}-{mode}.svg"
            path.write_text(fn(data, mode), encoding="utf-8")
            print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.1f} Ko")


if __name__ == "__main__":
    main()
