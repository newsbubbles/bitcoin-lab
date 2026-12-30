"""Monthly totals of Bitcoin blocks: heights, fees, and the blocks and seconds at each difficulty.

Usage: python tools/evidence/blocks.py FOLDER_FOR_RAW_ANSWERS FIRST_MONTH LAST_MONTH EXACT_MONTH
Months look like 2025-06. A block belongs to the month of the time in its header, in UTC.

Most months use the site's average fees over groups of blocks, because reading each block takes minutes.
A group that spans two months is split by block count. EXACT_MONTH is read block by block, to measure
the error.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

from fetch import get, save

SITE = "https://mempool.space/api/v1"
PAGE = 15


def ask(path: str) -> Any:
    return json.loads(get(f"{SITE}/{path}"))


def after(month: str) -> str:
    year, number = int(month[:4]), int(month[5:7])
    return f"{year + number // 12}-{number % 12 + 1:02d}"


def start_of(month: str) -> int:
    return int(datetime.fromisoformat(month + "-01").replace(tzinfo=UTC).timestamp())


def first_height(month: str) -> int:
    """The site answers with the last block at or before a time."""
    return int(ask(f"mining/blocks/timestamp/{start_of(month) - 1}")["height"]) + 1


def fee_total(groups: list[dict[str, Any]], first: int, last: int) -> int:
    """Each group's average, times its blocks inside the month."""
    heights = [g["avgHeight"] for g in groups]
    edges = [heights[0], *((a + b) / 2 for a, b in pairwise(heights)), heights[-1]]
    fees = 0.0
    for group, low, high in zip(groups, edges, edges[1:], strict=False):
        fees += group["avgFees"] * max(0.0, min(high, last + 1) - max(low, first))
    return round(fees)


def month_row(month: str, changes: list[list[Any]], groups: list[dict[str, Any]]) -> dict[str, Any]:
    first, last = first_height(month), first_height(after(month)) - 1
    begin, end = start_of(month), start_of(after(month))
    segments = []
    for (time, height, difficulty, _), following in zip(changes, [*changes[1:], None], strict=True):
        next_time, next_height = (following[0], following[1]) if following else (end, last + 1)
        blocks = min(next_height, last + 1) - max(height, first)
        if blocks > 0:
            seconds = min(next_time, end) - max(time, begin)
            segments.append({"difficulty": str(difficulty), "blocks": blocks, "seconds": seconds})
    assert sum(s["blocks"] for s in segments) == last - first + 1, month
    assert sum(s["seconds"] for s in segments) == end - begin, month
    fees = fee_total(groups, first, last)
    return {"first_height": first, "last_height": last, "fees_sats": fees, "segments": segments}


def exact_row(month: str) -> dict[str, Any]:
    low, high = first_height(month) - 20, first_height(after(month)) + 20
    with ThreadPoolExecutor(3) as pool:
        pages = pool.map(lambda top: ask(f"blocks/{top}"), range(low + PAGE - 1, high + PAGE, PAGE))
        blocks = {b["height"]: b for page in pages for b in page}
    assert sorted(blocks) == list(range(min(blocks), max(blocks) + 1)), "a block is missing"
    inside = [b for b in blocks.values() if start_of(month) <= b["timestamp"] < start_of(after(month))]
    heights = [b["height"] for b in inside]
    return {
        "month": month,
        "first_height": min(heights),
        "last_height": max(heights),
        "blocks": len(inside),
        "fees_sats": sum(b["extras"]["totalFees"] for b in inside),
        "claimed_reward_sats": sum(b["extras"]["reward"] for b in inside),
    }


def main() -> None:
    month, last, exact = sys.argv[2:5]
    changes = sorted(ask("mining/difficulty-adjustments/3y"), key=lambda c: c[1])
    groups = sorted(ask("mining/blocks/fees/3y"), key=lambda g: g["avgHeight"])
    months = {}
    while month <= last:
        months[month] = month_row(month, changes, groups)
        month = after(month)
    save(
        "bitcoin_months.json",
        {"source": SITE, "retrieved": "2026-12-30", "months": months, "exact": exact_row(exact)},
    )


if __name__ == "__main__":
    main()
