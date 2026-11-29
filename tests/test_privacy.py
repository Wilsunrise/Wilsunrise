"""Échoue si un nom de dépôt privé apparaît dans data/, assets/ ou le README.

La liste des dépôts privés est lue à l'exécution via l'API (GITHUB_TOKEN) et n'est
jamais écrite ni affichée : en cas d'échec, on indique le fichier et un numéro,
pas le nom (les journaux d'Actions d'un dépôt public sont publics).
Les noms de PROFILE_EXCLUDE sont vérifiés aussi.

Usage : GITHUB_TOKEN=… python tests/test_privacy.py   (code de sortie 1 en cas de fuite)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCANNED = [ROOT / "data", ROOT / "assets", ROOT / "live", ROOT / "README.md"]   # live/ : WebP de live-assets

QUERY = """
query($after: String) {
  viewer { repositories(first: 100, after: $after, privacy: PRIVATE,
                        ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
    pageInfo { hasNextPage endCursor }
    nodes { name nameWithOwner }
  } }
}"""


def private_names(token: str) -> list[str]:
    names: set[str] = set()
    after = None
    while True:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": QUERY, "variables": {"after": after}}).encode(),
            headers={"Authorization": f"bearer {token}", "User-Agent": "profile-privacy-test"},
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = json.load(r)
        if payload.get("errors"):
            sys.exit("test_privacy : erreur GraphQL, test impossible -> échec par prudence")
        conn = payload["data"]["viewer"]["repositories"]
        for n in conn["nodes"]:
            names.add(n["name"].lower())
            names.add(n["nameWithOwner"].lower())
        if not conn["pageInfo"]["hasNextPage"]:
            break
        after = conn["pageInfo"]["endCursor"]
    names |= {s.strip().lower() for s in os.environ.get("PROFILE_EXCLUDE", "").split(",") if s.strip()}
    return sorted(names)


def scan(names: list[str]) -> list[tuple[str, int]]:
    hits = []
    for base in SCANNED:
        if not base.exists():
            continue
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file())
        for f in files:
            text = f.read_bytes().decode("utf-8", errors="ignore").lower()
            for i, n in enumerate(names):
                if n in text:
                    hits.append((str(f.relative_to(ROOT)), i))
    return hits


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("test_privacy : GITHUB_TOKEN manquant -> échec par prudence")
        return 1
    names = private_names(token)
    hits = scan(names)
    files = sum(1 if b.is_file() else sum(1 for p in b.rglob("*") if p.is_file())
                for b in SCANNED if b.exists())
    if hits:
        for path, i in hits:
            print(f"FUITE : {path} contient le nom privé n°{i}")
        return 1
    print(f"test_privacy : OK ({len(names)} noms privés vérifiés dans {files} fichiers)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
