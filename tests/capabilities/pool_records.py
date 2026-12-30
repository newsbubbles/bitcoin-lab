"""Reads the saved pool events and lists every real swap with what was true around it."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from helpers import records

from bitcoin_lab.capabilities.pool_math import Pool, TickMap, price_at

SWAP = ("block", "log", "amount0", "amount1", "price", "tick", "liquidity")
POSITION = ("block", "log", "from_tick", "to_tick", "liquidity", "amount0", "amount1")
SMALL = {"block", "log", "tick", "from_tick", "to_tick", "ticks_from", "ticks_to"}
POOLS = ("USDC/WETH 0.05%", "WBTC/WETH 0.3%", "USDC/USDT 0.01%")


def _typed(row: Mapping[str, Any]) -> dict[str, Any]:
    return {k: int(v) if k in SMALL else str(v) for k, v in row.items()}


def _event(row: str) -> dict[str, Any]:
    kind, *values = row.split()
    return {"kind": kind, **_typed(dict(zip(SWAP if kind == "swap" else POSITION, values, strict=True)))}


@lru_cache(maxsize=4)
def history(name: str) -> dict[str, Any]:
    """The arguments of ``pool_replay`` for one pool, with the state that another service read at the end."""
    saved = next(p for p in records("pool_events.json")["pools"] if p["name"] == name)
    rows = [row.split() for row in saved["ticks"]]
    read_at = datetime.fromtimestamp(int(saved["terminal_block_time"]), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    ticks = [{"tick": int(tick), "gross": gross, "net": net} for tick, gross, net in rows]
    return {
        "source": "Ethereum event logs and pool storage",
        "observed_at": read_at,
        "available_at": read_at,
        "chain": "ethereum",
        "pool": saved["pool"],
        "fee": saved["fee"],
        "tick_spacing": saved["tick_spacing"],
        "anchor": {**_typed(saved["anchor"]), "ticks": ticks},
        "history": {
            "from_block": saved["anchor"]["block"] + 1,
            "to_block": saved["terminal"]["block"],
            "complete_because": "every log of the pool contract was asked for, block range by block range",
        },
        "events": [_event(row) for row in saved["events"]],
        "terminal": _typed(saved["terminal"]),
    }


@dataclass(frozen=True)
class Trade:
    before: Pool
    ticks: TickMap
    """The ticks as they were just before the trade. Do not change them."""
    after: Pool
    down: bool
    paid: int
    received: int
    last_reported: int
    """The liquidity that the swap before this one reported."""

    @property
    def passed(self) -> list[int]:
        """Ticks with liquidity strictly between the two prices, in the order of the trade."""
        low, high = sorted((self.before.price, self.after.price))
        found = [t for t in self.ticks.ticks if low < price_at(t) < high]
        return found[::-1] if self.down else found


def trades(name: str) -> Iterator[Trade]:
    """Every swap. Between swaps, only mints and burns change the pool."""
    past = history(name)
    start = past["anchor"]
    pool = Pool(int(start["price"]), start["tick"], int(start["liquidity"]))
    rows = [{"tick": t["tick"], "gross": int(t["gross"]), "net": int(t["net"])} for t in start["ticks"]]
    ticks = TickMap.of(start["ticks_from"], start["ticks_to"], rows)
    reported = pool.liquidity
    for event in past["events"]:
        if event["kind"] == "swap":
            amount0, amount1 = int(event["amount0"]), int(event["amount1"])
            after = Pool(int(event["price"]), event["tick"], int(event["liquidity"]))
            down = amount0 > 0
            paid, received = (amount0, -amount1) if down else (amount1, -amount0)
            yield Trade(pool, ticks, after, down, paid, received, reported)
            pool, reported = after, after.liquidity
            continue
        change = int(event["liquidity"]) * (1 if event["kind"] == "mint" else -1)
        ticks.change(event["from_tick"], change, change)
        ticks.change(event["to_tick"], change, -change)
        if event["from_tick"] <= pool.tick < event["to_tick"]:
            pool = Pool(pool.price, pool.tick, pool.liquidity + change)
