"""Read public records slowly, with a generic client name, and keep each raw answer in a folder.

The fixtures under ``tests/capabilities/fixtures`` come from these scripts. They are not part of the package.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parents[2] / "tests" / "capabilities" / "fixtures"
AGENT = "bitcoin-lab-evidence/1"
PAUSE_SECONDS = 0.25


def folder() -> Path:
    """The folder for raw answers is the first command line argument."""
    if len(sys.argv) < 2:
        sys.exit(f"Usage: python {sys.argv[0]} FOLDER_FOR_RAW_ANSWERS")
    path = Path(sys.argv[1])
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read(request: urllib.request.Request) -> bytes:
    """Free servers sometimes do not answer. Ask up to five times, more slowly each time."""
    for attempt in range(1, 6):
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                return bytes(reply.read())
        except TimeoutError:
            print("no answer, attempt", attempt, flush=True)
            time.sleep(2 * attempt)
    raise TimeoutError(request.full_url)


def get(url: str, body: Any = None) -> bytes:
    """GET, or POST when there is a body. An answer that is already in the folder is not asked for again."""
    sent = None if body is None else json.dumps(body).encode()
    name = hashlib.sha256(url.encode() + (sent or b"")).hexdigest()[:32]
    kept = folder() / name
    if not kept.exists():
        time.sleep(PAUSE_SECONDS)
        headers = {"User-Agent": AGENT} | ({"Content-Type": "application/json"} if sent else {})
        request = urllib.request.Request(url, data=sent, headers=headers)
        kept.write_bytes(_read(request))
    return kept.read_bytes()


def save(name: str, value: Any) -> None:
    FIXTURES.mkdir(exist_ok=True)
    text = json.dumps(value, indent=1, ensure_ascii=False) + "\n"
    (FIXTURES / name).write_text(text, encoding="utf-8", newline="\n")
    print(name, len(text), "bytes")


SEC_FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"


def sec_facts(cik: int, concepts: list[str], since: str) -> list[dict[str, Any]]:
    """Dollar facts that a company reported under these concepts, for periods that end on or after a day.

    When several filings repeat a fact, the first one is kept, because it says when a reader could know it.
    """
    known = json.loads(get(SEC_FACTS.format(cik)))["facts"]["us-gaap"]
    rows: dict[tuple[str, str, str], dict[str, Any]] = {}
    for concept in concepts:
        for fact in known.get(concept, {"units": {}})["units"].get("USD", []):
            if fact["end"] < since:
                continue
            key = (concept, fact.get("start", ""), fact["end"])
            if key in rows and rows[key]["filed"] <= fact["filed"]:
                continue
            rows[key] = {
                "concept": concept,
                "start": fact.get("start"),
                "end": fact["end"],
                "value": fact["val"],
                "filed": fact["filed"],
                "accession": fact["accn"],
            }
    return [rows[k] for k in sorted(rows)]
