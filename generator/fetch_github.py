"""Collecte les données GitHub du profil et n'écrit que des agrégats.

Sources (dépôts privés compris) :
- GraphQL contributionsCollection, année par année depuis la première contribution :
  dépôts où des commits ont été faits (commitContributionsByRepository). Pour les
  dépôts privés, l'API ne donne souvent qu'un total anonyme
  (restrictedContributionsCount) : la liste est complétée par viewer.repositories
  et repositoriesContributedTo ;
- GraphQL : historique de la branche par défaut de chaque dépôt, filtré sur l'auteur
  (identifiant et date de chaque commit) ;
- REST /repos/{o}/{r}/commits/{sha} : fichiers modifiés par chaque commit.

Langage d'un commit : d'après l'extension des fichiers qu'il modifie (table EXT).
Chaque commit compte pour 1, réparti entre ses langages au prorata des lignes
modifiées. Les fichiers de texte et de configuration (Markdown, YAML : PROSE) ne
comptent que si le commit ne touche aucun fichier de code. Un commit sans fichier
reconnu compte en « Autre ».

Cache : .cache/commit-langs-v2.json associe l'identifiant (sha) d'un commit au nombre
de lignes modifiées par langage (avant pondération), pour ne pas redemander les
commits déjà vus. Il ne contient ni nom de
dépôt ni message. Il n'est pas versionné ; en CI il est conservé par actions/cache.

Sortie : data/github.json, qui ne contient QUE langages, mois, heures et nombres
(dont les contributions par semaine du calendrier public, pour la ville).
Aucun nom de dépôt, aucune description, aucun message de commit n'est écrit ni affiché
(les journaux d'Actions d'un dépôt public sont publics).

Les commits automatiques de l'ancien workflow de citations (signés au nom du compte)
sont écartés en mémoire.

Variables d'environnement :
- GITHUB_TOKEN (obligatoire) : en CI, le secret PROFILE_TOKEN ; en local, `gh auth token`.
- PROFILE_EXCLUDE (obligatoire, peut être vide) : dépôts à ignorer complètement,
  séparés par des virgules. Leur historique et leurs fichiers ne sont jamais demandés.
  La liste vient d'un secret : elle n'apparaît dans aucun fichier du dépôt.

Usage : GITHUB_TOKEN=… PROFILE_EXCLUDE=… python generator/fetch_github.py [--today AAAA-MM-JJ]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "github.json"
CACHE = ROOT / ".cache" / "commit-langs-v2.json"
TZ = ZoneInfo("Europe/Paris")
GRAPHQL = "https://api.github.com/graphql"
REST = "https://api.github.com"
WINDOW_DAYS = 30
OTHER = "Autre"

# Commits automatiques signés au nom du compte (ancien workflow, supprimé en 2026).
AUTOMATED_HEADLINES = {"Updated README with a random quote"}

# Extension -> langage (noms de GitHub Linguist). Les extensions absentes sont ignorées.
EXT = {
    ".py": "Python", ".pyw": "Python", ".ipynb": "Jupyter Notebook",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "SCSS",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".vue": "Vue", ".svelte": "Svelte",
    ".c": "C", ".h": "C", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++",
    ".ino": "Arduino", ".cs": "C#", ".java": "Java", ".kt": "Kotlin", ".swift": "Swift",
    ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP", ".lua": "Lua",
    ".m": "MATLAB", ".sce": "Scilab", ".sci": "Scilab",
    ".vhd": "VHDL", ".vhdl": "VHDL", ".v": "Verilog", ".sv": "SystemVerilog",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".ps1": "PowerShell",
    ".sql": "SQL", ".tex": "TeX", ".md": "Markdown", ".yml": "YAML", ".yaml": "YAML",
}
PROSE = {"Markdown", "YAML"}  # comptés seulement en l'absence de code
SKIP_PARTS = {"node_modules", "vendor", "dist", "build", "__pycache__", ".venv"}
SKIP_SUFFIXES = (".min.js", ".min.css")


def _request(url: str, token: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-generator",
                 "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # Pas d'URL dans le message : elle contient le nom du dépôt.
        raise SystemExit(f"Erreur HTTP {e.code} pendant la collecte") from None


def gql(token: str, query: str, **variables) -> dict:
    payload = _request(GRAPHQL, token, {"query": query, "variables": variables})
    if payload.get("errors"):
        # Les messages d'erreur peuvent citer un dépôt : on ne garde que leur type.
        kinds = sorted({e.get("type", "ERROR") for e in payload["errors"]})
        raise SystemExit(f"Erreur GraphQL : {', '.join(kinds)}")
    return payload["data"]


Q_VIEWER = "{ viewer { id contributionsCollection { contributionYears } } }"

# Calendrier public de contributions (12 derniers mois), pour la ville (carte 06).
Q_CALENDAR = """{ viewer { contributionsCollection { contributionCalendar {
  weeks { firstDay contributionDays { contributionCount } } } } } }"""


def calendar_weeks(token: str) -> list[dict]:
    weeks = gql(token, Q_CALENDAR)["viewer"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [{"start": w["firstDay"], "count": sum(d["contributionCount"] for d in w["contributionDays"])}
            for w in weeks]

Q_YEAR = """
query($from: DateTime!, $to: DateTime!) {
  viewer { contributionsCollection(from: $from, to: $to) {
    commitContributionsByRepository(maxRepositories: 100) { repository { owner { login } name } }
  } }
}"""

Q_OWNED = """
query($after: String) {
  viewer {
    repositories(first: 100, after: $after,
                 ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
      pageInfo { hasNextPage endCursor }
      nodes { owner { login } name }
    }
    repositoriesContributedTo(first: 100, contributionTypes: [COMMIT], includeUserRepositories: true) {
      nodes { owner { login } name }
    }
  }
}"""

Q_HISTORY = """
query($owner: String!, $name: String!, $author: ID!, $after: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef { target { ... on Commit {
      history(first: 100, after: $after, author: {id: $author}) {
        pageInfo { hasNextPage endCursor }
        nodes { oid authoredDate messageHeadline }
      }
    } } }
  }
}"""


def discover_repos(token: str, years: list[int]) -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for y in years:
        data = gql(token, Q_YEAR, **{"from": f"{y}-01-01T00:00:00Z", "to": f"{y}-12-31T23:59:59Z"})
        for item in data["viewer"]["contributionsCollection"]["commitContributionsByRepository"]:
            r = item["repository"]
            found.add((r["owner"]["login"], r["name"]))
    after = None
    while True:
        v = gql(token, Q_OWNED, after=after)["viewer"]
        nodes = v["repositories"]["nodes"] + (v["repositoriesContributedTo"]["nodes"] if after is None else [])
        found |= {(r["owner"]["login"], r["name"]) for r in nodes}
        page = v["repositories"]["pageInfo"]
        if not page["hasNextPage"]:
            return found
        after = page["endCursor"]


def history(token: str, owner: str, name: str, author: str) -> list[tuple[str, datetime]]:
    out: list[tuple[str, datetime]] = []
    after = None
    while True:
        repo = gql(token, Q_HISTORY, owner=owner, name=name, author=author, after=after)["repository"]
        if not repo["defaultBranchRef"]:  # dépôt vide
            return out
        hist = repo["defaultBranchRef"]["target"]["history"]
        out += [(n["oid"], datetime.fromisoformat(n["authoredDate"].replace("Z", "+00:00")))
                for n in hist["nodes"] if n["messageHeadline"] not in AUTOMATED_HEADLINES]
        if not hist["pageInfo"]["hasNextPage"]:
            return out
        after = hist["pageInfo"]["endCursor"]


def language_of(path: str) -> str | None:
    p = PurePosixPath(path)
    if any(part in SKIP_PARTS for part in p.parts) or p.name.endswith(SKIP_SUFFIXES):
        return None
    return EXT.get(p.suffix.lower())


def commit_lines(token: str, owner: str, name: str, sha: str) -> dict[str, int]:
    """Lignes modifiées par langage dans un commit, d'après ses fichiers."""
    weights: Counter[str] = Counter()
    page = 1
    while True:  # l'API pagine les fichiers par 300
        data = _request(f"{REST}/repos/{quote(owner)}/{quote(name)}/commits/{sha}?page={page}", token)
        files = data.get("files", [])
        for f in files:
            lang = language_of(f["filename"])
            if lang:
                weights[lang] += max(f.get("changes", 0), 1)
        if len(files) < 300:
            break
        page += 1
    return dict(weights.most_common())


def shares(lines: dict[str, int]) -> dict[str, float]:
    """Parts d'un commit (somme 1). Le texte ne compte que s'il n'y a pas de code."""
    code = {k: v for k, v in lines.items() if k not in PROSE}
    kept = code or lines
    total = sum(kept.values())
    if not total:
        return {OTHER: 1.0}
    return {k: round(v / total, 4) for k, v in kept.items()}


def aggregate(commits: list[tuple[datetime, dict[str, float]]], today: date) -> dict:
    """commits : (date UTC, parts de langages). Ne garde que des agrégats."""
    local = sorted(((t.astimezone(TZ), langs) for t, langs in commits), key=lambda c: c[0])
    local = [c for c in local if c[0].date() <= today]
    window_start = today - timedelta(days=WINDOW_DAYS - 1)

    recent: Counter[str] = Counter()
    recent_commits = 0
    overall: Counter[str] = Counter()
    months: dict[str, Counter[str]] = defaultdict(Counter)
    month_commits: Counter[str] = Counter()
    matrix = [[0] * 24 for _ in range(7)]  # [jour, lundi = 0][heure]

    for t, langs in local:
        key = f"{t:%Y-%m}"
        month_commits[key] += 1
        matrix[t.weekday()][t.hour] += 1
        for lang, share in langs.items():
            months[key][lang] += share
            overall[lang] += share
        if t.date() >= window_start:
            recent_commits += 1
            for lang, share in langs.items():
                recent[lang] += share

    first = local[0][0].date() if local else today
    month_list = []
    y, m = first.year, first.month
    while (y, m) <= (today.year, today.month):
        key = f"{y:04d}-{m:02d}"
        langs = months.get(key, Counter())
        month_list.append({
            "month": key,
            "commits": month_commits.get(key, 0),
            "dominant": max(langs, key=langs.get) if langs else None,
            "languages": {k: round(v, 2) for k, v in langs.most_common() if round(v, 2) > 0},
        })
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

    total_recent = sum(recent.values()) or 1
    total_overall = sum(overall.values()) or 1
    return {
        "as_of": today.isoformat(),
        "timezone": "Europe/Paris",
        "weighting": "1 commit = 1, réparti entre les langages des fichiers modifiés "
                     "au prorata des lignes modifiées ; Markdown et YAML seulement sans code",
        "first_commit_month": f"{first:%Y-%m}",
        "total_commits": len(local),
        "languages_overall": [{"language": k, "share": round(v / total_overall, 4)}
                              for k, v in overall.most_common() if round(v / total_overall, 4) > 0],
        "recent": {
            "window_days": WINDOW_DAYS,
            "from": window_start.isoformat(),
            "to": today.isoformat(),
            "commits": recent_commits,
            "languages": [{"language": k, "share": round(v / total_recent, 4), "weight": round(v, 2)}
                          for k, v in recent.most_common() if round(v, 2) > 0],
        },
        "months": month_list,
        "rhythm": {
            "weekdays": ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"],
            "by_hour": [sum(matrix[d][h] for d in range(7)) for h in range(24)],
            "by_weekday": [sum(row) for row in matrix],
            "matrix": matrix,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", type=date.fromisoformat, default=datetime.now(TZ).date())
    args = ap.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN manquant")
    if "PROFILE_EXCLUDE" not in os.environ:
        sys.exit("PROFILE_EXCLUDE manquant (mettre une chaîne vide s'il n'y a rien à exclure)")
    exclude = {s.strip().lower() for s in os.environ["PROFILE_EXCLUDE"].split(",") if s.strip()}

    viewer = gql(token, Q_VIEWER)["viewer"]
    years = sorted(viewer["contributionsCollection"]["contributionYears"])
    # Le filtre s'applique avant toute requête propre à un dépôt.
    repos = {r for r in discover_repos(token, years)
             if r[1].lower() not in exclude and f"{r[0]}/{r[1]}".lower() not in exclude}

    cache: dict[str, dict[str, int]] = {}
    if CACHE.exists():
        cache = json.loads(CACHE.read_text(encoding="utf-8"))

    commits: list[tuple[datetime, dict[str, float]]] = []
    used = fetched = 0
    for owner, name in sorted(repos):
        hist = history(token, owner, name, viewer["id"])
        if not hist:
            continue
        used += 1
        for sha, when in hist:
            if sha not in cache:
                cache[sha] = commit_lines(token, owner, name, sha)
                fetched += 1
            commits.append((when, shares(cache[sha])))

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, sort_keys=True, separators=(",", ":")), encoding="utf-8")

    data = aggregate(commits, args.today)
    data["calendar_weeks"] = calendar_weeks(token)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Journal sans aucun nom de dépôt.
    print(f"{OUT.relative_to(ROOT)} : {used} dépôts, {data['total_commits']} commits "
          f"({fetched} nouveaux analysés, {len(cache) - fetched} en cache), "
          f"{data['recent']['commits']} sur {WINDOW_DAYS} jours")


if __name__ == "__main__":
    main()
