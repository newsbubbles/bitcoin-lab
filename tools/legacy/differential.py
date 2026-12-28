"""Compare the port with the original on fresh, random calls that no fixture contains.

Usage: uv run python tools/legacy/differential.py LEGACY_CHECKOUT [CALLS] [SEED]

Each call is a frozen one with one to three random changes. Both programs answer, and the answers must be
the same text. Needs Node and a checkout of the original at the pinned commit. Run it with TZ=UTC.
"""

import copy
import gzip
import json
import os
import random
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.errors import error_dict
from bitcoin_lab.operations import execute_operation
from mutate import change

HERE = Path(__file__).parent
FROZEN = HERE.parents[1] / "tests/parity/fixtures/operations.json.gz"
SLOW = {"check_invariants"}
WORKERS = 5


def light(arguments: Any) -> bool:
    """Leave out calls that take long. The frozen fixtures already hold the largest ones."""
    text = json.dumps(arguments)
    return len(text) < 20_000


def make_calls(count: int, seed: int) -> list[list[Any]]:
    pick = random.Random(seed)
    cases = json.loads(gzip.decompress(FROZEN.read_bytes()))
    frozen = [c for c in cases if c["ok"] and c["operation"] not in SLOW]
    calls: list[list[Any]] = []
    while len(calls) < count:
        case = pick.choice(frozen)
        arguments = copy.deepcopy(case.get("args", {}))
        for _ in range(pick.choice([1, 1, 1, 2, 3])):
            change(pick, arguments)
        if light(arguments):
            calls.append([case["operation"], arguments])
    return calls


def answer(call: list[Any]) -> list[Any]:
    try:
        return [True, dumps(execute_operation(*call))]
    except Exception as error:
        return [False, dumps(error_dict(error))]


def main() -> int:
    legacy, count, seed = sys.argv[1], int((sys.argv[2:3] or ["1000"])[0]), int((sys.argv[3:4] or ["1"])[0])
    calls = make_calls(count, seed)
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "calls.json"), Path(folder, "answers.json")
        source.write_text(json.dumps(calls), encoding="utf-8")
        command = ["node", str(HERE / "answer.mjs"), legacy, str(source), str(target)]
        node = subprocess.Popen(command, env={**os.environ, "TZ": "UTC"})
        with ProcessPoolExecutor(WORKERS) as pool:
            ours = list(pool.map(answer, calls, chunksize=4))
        if node.wait():
            return 1
        theirs = json.loads(target.read_text(encoding="utf-8"))
    tally = Counter("answered" if reply[0] else "refused" for reply in theirs)
    reached = Counter(call[0] for call, reply in zip(calls, theirs, strict=True) if reply[0])
    different = [i for i in range(count) if ours[i] != theirs[i]]
    same = count - len(different)
    print(f"{count} calls, seed {seed}: {same} the same, {len(different)} different, {dict(tally)}")
    print("answered, by operation:", dict(sorted(reached.items())))
    for i in different[:12]:
        a, b = ours[i][1], theirs[i][1]
        at = next((n for n, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
        print("\n", calls[i][0], json.dumps(calls[i][1])[:700])
        print("  port:    ", a[max(0, at - 90) : at + 160])
        print("  original:", b[max(0, at - 90) : at + 160])
    return 1 if different else 0


if __name__ == "__main__":
    raise SystemExit(main())
