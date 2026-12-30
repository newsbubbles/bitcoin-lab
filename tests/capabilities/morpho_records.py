"""Reads the saved Morpho events and lists every real accrual with what was true around it."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from helpers import records

from bitcoin_lab.capabilities.morpho_math import curve

MARKETS = ("cbBTC/USDC", "WBTC/USDC", "FXRP/RLUSD", "RLP/USDC", "sNUSD/USDC")
FLOW = ("assets", "shares")
NUMBERS = {
    "accrue": ("rate", "interest", "fee_shares"),
    "supply": FLOW,
    "withdraw": FLOW,
    "borrow": FLOW,
    "repay": FLOW,
    "supply_collateral": ("assets",),
    "withdraw_collateral": ("assets",),
    "liquidate": ("repaid_assets", "repaid_shares", "seized", "bad_debt_assets", "bad_debt_shares"),
    "set_fee": ("fee",),
}
POSITION = ("supply_shares", "borrow_shares", "collateral")
SCOPE = ("source", "observed_at", "available_at", "chain", "contract", "irm", "market")


def saved(name: str) -> dict[str, Any]:
    return dict(records("morpho_events.json")["markets"][MARKETS.index(name)])


def _event(row: str, accounts: list[str]) -> dict[str, Any]:
    kind, block, log, time, who, *numbers = row.split()
    event = {"kind": kind, "block": int(block), "log": int(log), "time": int(time)}
    event |= {} if who == "-" else {"account": accounts[int(who)]}
    return event | dict(zip(NUMBERS[kind], numbers, strict=True))


def _state(state: Mapping[str, Any], accounts: list[str], rows: list[str]) -> dict[str, Any]:
    held = [dict(zip(POSITION, row.split(), strict=True)) for row in rows]
    return {
        **{k: v if k in {"block", "time"} else str(v) for k, v in state.items()},
        "positions": [{"account": a, **one} for a, one in zip(accounts, held, strict=True)],
    }


@lru_cache(maxsize=8)
def history(name: str) -> dict[str, Any]:
    """The arguments of ``morpho_replay`` for one market, with the end that another service read."""
    file, one = records("morpho_events.json"), saved(name)
    read_at = datetime.fromtimestamp(one["terminal_block_time"], UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    accounts = one["accounts"]
    return {
        "source": "Ethereum event logs and Morpho storage",
        "observed_at": read_at,
        "available_at": read_at,
        "chain": "ethereum",
        "contract": file["contract"],
        "irm": file["irm"],
        "market": one["market"],
        "anchor": _state(one["anchor"], accounts, one["anchor_positions"]),
        "history": {
            "from_block": one["anchor"]["block"] + 1,
            "to_block": one["terminal"]["block"],
            "complete_because": "every log of the market was asked for, block range by block range",
        },
        "events": [_event(row, accounts) for row in one["events"]],
        "terminal": _state(one["terminal"], accounts, one["terminal_positions"]),
    }


@dataclass(frozen=True)
class Step:
    """The time from one accrual to the next one, and what the next one added."""

    from_time: int
    to_time: int
    supply_assets: int
    supply_shares: int
    borrow_assets: int
    borrow_shares: int
    rate: int
    interest: int
    target: int
    """The stored rate at target at the start. The calculations never get it."""
    next_target: int

    def window(self, seen: str) -> dict[str, Any]:
        return {
            "from_time": self.from_time,
            "to_time": self.to_time,
            "supply_assets": str(self.supply_assets),
            "borrow_assets": str(self.borrow_assets),
            "seen": {"kind": seen, seen: str(getattr(self, seen))},
        }


SIGNS = {"supply": 1, "borrow": 1, "withdraw": -1, "repay": -1}


@lru_cache(maxsize=8)
def steps(name: str) -> tuple[Step, ...]:
    """Every accrual. The totals are only added up from the events, without the code that is tested."""
    past = history(name)
    start = past["anchor"]
    now = {k: int(start[k]) for k in ("supply_assets", "supply_shares", "borrow_assets", "borrow_shares")}
    time, target, found = start["time"], int(start["rate_at_target"]), []
    for event in past["events"]:
        n = {k: int(event[k]) for k in NUMBERS[event["kind"]]}
        if event["kind"] == "accrue":
            used = now["borrow_assets"] * 10**18 // now["supply_assets"]
            _, end = curve(used, target, event["time"] - time)
            found.append(Step(time, event["time"], **now, **_seen(n), target=target, next_target=end))
            time, target = event["time"], end
            now["supply_assets"] += n["interest"]
            now["borrow_assets"] += n["interest"]
            now["supply_shares"] += n["fee_shares"]
        elif event["kind"] in SIGNS:
            side = "supply" if event["kind"] in {"supply", "withdraw"} else "borrow"
            now[f"{side}_assets"] += SIGNS[event["kind"]] * n["assets"]
            now[f"{side}_shares"] += SIGNS[event["kind"]] * n["shares"]
        elif event["kind"] == "liquidate":
            now["borrow_assets"] -= n["repaid_assets"] + n["bad_debt_assets"]
            now["borrow_shares"] -= n["repaid_shares"] + n["bad_debt_shares"]
            now["supply_assets"] -= n["bad_debt_assets"]
    return tuple(found)


def _seen(numbers: Mapping[str, int]) -> dict[str, int]:
    return {k: numbers[k] for k in ("rate", "interest")}
