"""Read contracts and events of Ethereum through two public nodes of different operators."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from fetch import get

NODE, OTHER_NODE = "https://rpc.mevblocker.io", "https://eth.drpc.org"
ANCHOR = 26_700_000
"""One start block, chosen before any event after it was read."""
MULTICALL, AGGREGATE = "0xca11bde05977b3631167028862be2a173976ca11", "0x252dba42"


def ask(node: str, method: str, *params: Any) -> Any:
    return json.loads(get(node, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))["result"]


def signed(word: str) -> int:
    value = int(word, 16)
    return value - 2**256 if value >> 255 else value


def words(data: str) -> list[int]:
    return [signed(data[i : i + 64]) for i in range(0, len(data), 64)]


def calls(node: str, pool: str, block: int, asked: Sequence[str]) -> list[list[int]]:
    """Many reads of one contract at one block, packed into a few calls of the Multicall contract."""
    results = []
    for start in range(0, len(asked), 200):
        part = [d.removeprefix("0x") for d in asked[start : start + 200]]
        items = [
            pool.removeprefix("0x").zfill(64)
            + f"{64:064x}{len(d) // 2:064x}"
            + d.ljust(-(-len(d) // 64) * 64, "0")
            for d in part
        ]
        offsets, place = "", 32 * len(items)
        for item in items:
            offsets, place = offsets + f"{place:064x}", place + len(item) // 2
        data = f"{AGGREGATE}{32:064x}{len(items):064x}{offsets}{''.join(items)}"
        body = ask(node, "eth_call", {"to": MULTICALL, "data": data}, hex(block))[2 + 3 * 64 :]
        for i in range(len(items)):
            at = int(body[64 * i : 64 * (i + 1)], 16) * 2
            size = int(body[at : at + 64], 16) * 2
            results.append(words(body[at + 64 : at + 64 + size]))
    return results


def argument(selector: str, value: int) -> str:
    return selector + format(value % 2**256, "064x")
