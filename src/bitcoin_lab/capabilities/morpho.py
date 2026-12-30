"""One market of Morpho Blue: its ledger after a history, one accrual forward, its hidden rate at target."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any

from bitcoin_lab.capabilities.fields import Field, Group, Kinds, ListOf, Text, Whole, WholeRange, refuse
from bitcoin_lab.capabilities.frame import Capability, Finding, capability
from bitcoin_lab.capabilities.morpho_math import (
    MAX_BORROW_RATE,
    MAX_FEE,
    MAX_RATE,
    MAX_TOTAL,
    MIN_RATE,
    VIRTUAL_ASSETS,
    VIRTUAL_SHARES,
    WAD,
    YEAR,
    Market,
    accrue,
    assets_down,
    assets_up,
    curve,
    first_at_least,
    interest_on,
    shares_down,
    shares_up,
)
from bitcoin_lab.capabilities.numbers import Range

SUPPORTED = {
    (
        "ethereum",
        "0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb",
        "0x870ac11d48b15db9a138cf899d20f13f79ba00bc",
    ): "Morpho Blue 1.0.0 with the AdaptiveCurveIrm contract"
}
"""Chain, Morpho contract and interest rate contract. Only what was checked against real events is here."""
WINDOWS_KEPT = 24

_ADDRESS = r"0x[0-9a-f]{40}"
_ACCOUNT = Text("Address of the account that owns the position, in small letters.", _ADDRESS)
_BLOCK = Whole("Block number.", 0, 2**63)
_TIME = Whole("Block time in seconds since 1970, as the contract sees it.", 0, 2**63)
_TOTAL = Whole("Raw units.", 0, MAX_TOTAL)
_MARKET_FIELDS: Mapping[str, Field] = {
    "chain": Text("Chain of the market. Only ethereum is supported."),
    "contract": Text("Address of the Morpho contract, in small letters.", _ADDRESS),
    "irm": Text("Address of the interest rate contract of the market, in small letters.", _ADDRESS),
    "market": Text("Market id.", r"0x[0-9a-f]{64}"),
}
_TOTALS_FIELDS: Mapping[str, Field] = {
    "time": Whole("Time of the last accrual that is stored (lastUpdate), in seconds since 1970.", 0, 2**63),
    "supply_assets": Whole("Total supplied assets in raw units of the loan token.", 0, MAX_TOTAL),
    "supply_shares": Whole("Total supply shares.", 0, MAX_TOTAL),
    "borrow_assets": Whole("Total borrowed assets in raw units of the loan token.", 0, MAX_TOTAL),
    "borrow_shares": Whole("Total borrow shares.", 0, MAX_TOTAL),
    "fee": Whole("Part of the interest that goes to the fee recipient, times 10**18.", 0, MAX_FEE),
}
_RATE_AT_TARGET = "Rate at 90% utilization that the interest rate contract stores, per second, times 10**18."
_POSITION = Group(
    "One account.",
    {"account": _ACCOUNT, "supply_shares": _TOTAL, "borrow_shares": _TOTAL, "collateral": _TOTAL},
)
_POSITIONS = ListOf("Accounts to follow through the history, all of them read at this block.", _POSITION, 0)


def _scope(values: Mapping[str, Any]) -> dict[str, Any]:
    """The market, once the contracts are ones whose arithmetic this package has."""
    key = (values["chain"], values["contract"], values["irm"])
    if key not in SUPPORTED:
        refuse(
            "UNSUPPORTED",
            "$.irm" if any(key[:2] == known[:2] for known in SUPPORTED) else "$.contract",
            "This deployment is not supported",
            "Only the listed contracts were checked. Another deployment can round or calculate differently.",
            {"supported": [dict(zip(("chain", "contract", "irm"), k, strict=True)) for k in SUPPORTED]},
        )
    return {**{name: values[name] for name in _MARKET_FIELDS}, "code": SUPPORTED[key]}


def _market(state: Mapping[str, Any], path: str) -> Market:
    if state["borrow_assets"] > state["supply_assets"]:
        refuse(
            "INCONSISTENT",
            f"{path}.borrow_assets",
            "More is borrowed than supplied",
            "Morpho never stores this. Read all totals from the same block.",
        )
    return Market(**{name: state[name] for name in _TOTALS_FIELDS})


def _yearly(rate: Fraction | int) -> Fraction:
    return Fraction(rate) * YEAR / WAD


# Replay

_EVENT: Mapping[str, Field] = {
    "block": _BLOCK,
    "log": Whole("Position of the event in its block: the log index.", 0, 2**63),
    "time": _TIME,
}
_WITH_ACCOUNT = frozenset({"account"})
_WHO: Mapping[str, Field] = {
    "account": Text(
        "Address of the account that owns the position (onBehalf or borrower). Needed to follow positions.",
        _ADDRESS,
    )
}
_FLOW = Group(
    "Assets that move, and the shares that the contract gave or took for them.",
    {**_EVENT, **_WHO, "assets": _TOTAL, "shares": _TOTAL},
    _WITH_ACCOUNT,
)
_COLLATERAL = Group(
    "Collateral that moves, in raw units of the collateral token.",
    {**_EVENT, **_WHO, "assets": _TOTAL},
    _WITH_ACCOUNT,
)
_EVENTS = Kinds(
    "What happened.",
    {
        "accrue": Group(
            "The contract adds interest (AccrueInterest).",
            {
                **_EVENT,
                "rate": Whole("Average borrow rate per second, times 10**18.", 0, MAX_BORROW_RATE),
                "interest": _TOTAL,
                "fee_shares": _TOTAL,
            },
        ),
        "supply": _FLOW,
        "withdraw": _FLOW,
        "borrow": _FLOW,
        "repay": _FLOW,
        "supply_collateral": _COLLATERAL,
        "withdraw_collateral": _COLLATERAL,
        "liquidate": Group(
            "Somebody repays a loan and takes collateral.",
            {
                **_EVENT,
                **_WHO,
                "repaid_assets": _TOTAL,
                "repaid_shares": _TOTAL,
                "seized": Whole("Collateral that is taken, in raw units.", 0, MAX_TOTAL),
                "bad_debt_assets": _TOTAL,
                "bad_debt_shares": _TOTAL,
            },
            _WITH_ACCOUNT,
        ),
        "set_fee": Group("The owner of Morpho changes the fee.", {**_EVENT, "fee": _TOTALS_FIELDS["fee"]}),
    },
)
_STATE_FIELDS: Mapping[str, Field] = {
    "block": _BLOCK,
    **_TOTALS_FIELDS,
    "rate_at_target": Whole(
        _RATE_AT_TARGET + " Leave it out if you do not know it. The rates are then taken from the events.",
        MIN_RATE,
        MAX_RATE,
    ),
    "positions": _POSITIONS,
}
_REPLAY_FIELDS: Mapping[str, Field] = {
    **_MARKET_FIELDS,
    "fee_recipient": Text(
        "Address that gets the fee shares. Needed to follow positions if a fee is charged.", _ADDRESS
    ),
    "anchor": Group(
        "Stored state of the market at the end of one block.",
        _STATE_FIELDS,
        frozenset({"rate_at_target", "positions"}),
    ),
    "history": Group(
        "The blocks that the list of events covers.",
        {
            "from_block": _BLOCK,
            "to_block": _BLOCK,
            "complete_because": Text("How you know that no event of these blocks is missing."),
        },
    ),
    "events": ListOf("Every event of the market in these blocks, in chain order.", _EVENTS, 0, 200_000),
    "terminal": Group(
        "State that somebody else read at the end of the last block, to compare with.",
        _STATE_FIELDS,
        frozenset({"rate_at_target", "positions"}),
    ),
}


@dataclass(slots=True)
class _Ledger:
    """The market while the events run through it."""

    market: Market
    rate: int | None
    recipient: str | None
    positions: dict[str, dict[str, int]]
    collateral: int = 0
    fee_shares: int = 0
    interest: int = 0
    bad_debt: int = 0
    windows: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)

    def position(self, account: str | None, path: str, **change: int) -> dict[str, int] | None:
        """Change the position of an account, if it is one that is followed."""
        if not self.positions:
            return None
        if account is None:
            refuse(
                "UNIDENTIFIED",
                f"{path}.account",
                "The event does not say whose position changes",
                "Give the account of every event, or leave out the positions.",
            )
        held = self.positions.get(account)
        if held is None:
            return None
        for name, amount in change.items():
            held[name] += amount
            if held[name] < 0:
                refuse(
                    "INCONSISTENT",
                    path,
                    f"The account does not have this much ({name})",
                    "An earlier event is missing, or the position is from another block.",
                )
        _backed(held, path)
        return held


def _backed(held: Mapping[str, int], path: str) -> None:
    """At any price, the contract lends nothing without collateral, and a liquidation leaves no such debt."""
    if held["borrow_shares"] and not held["collateral"]:
        refuse(
            "INCONSISTENT",
            path,
            "The account would have debt and no collateral, which the contract does not allow",
            "A change of collateral, a repayment or a bad debt is missing, or the position is from another "
            "block.",
        )


def _missing(path: str, message: str, details: Mapping[str, Any] | None = None) -> None:
    refuse(
        "INCONSISTENT",
        path,
        message,
        "An event before it is missing, repeated or out of order, or the anchor is wrong.",
        details,
    )


def _accrual(book: _Ledger, event: Mapping[str, Any], path: str) -> None:
    before, seconds = book.market, event["time"] - book.market.time
    if seconds <= 0:
        _missing(
            f"{path}.time", "No time passed since the last accrual, so the contract would not add interest"
        )
    if book.rate is not None:
        rate, end = curve(before.utilization, book.rate, seconds)
        if rate != event["rate"]:
            _missing(
                f"{path}.rate",
                "The rate does not follow from the state before it",
                {"calculated": str(rate), "utilization": str(before.utilization), "seconds": seconds},
            )
        book.rate = end
    after, interest, fee_shares = accrue(before, event["time"], event["rate"])
    if (interest, fee_shares) != (event["interest"], event["fee_shares"]):
        _missing(
            f"{path}.interest",
            "The interest or the fee shares do not follow from the state before it",
            {"calculated": [str(interest), str(fee_shares)]},
        )
    if fee_shares and book.positions:
        if book.recipient is None:
            refuse(
                "UNIDENTIFIED",
                "$.fee_recipient",
                "A fee is charged, and it is not known who gets the shares",
                "Give the fee recipient, or leave out the positions.",
            )
        book.position(book.recipient, path, supply_shares=fee_shares)
    book.market = after
    book.interest += interest
    book.fee_shares += fee_shares
    book.windows.append(
        {
            "from_time": before.time,
            "to_time": event["time"],
            "supply_assets": before.supply_assets,
            "borrow_assets": before.borrow_assets,
            "seen": {"kind": "rate", "rate": event["rate"]},
        }
    )
    del book.windows[:-WINDOWS_KEPT]


def _flow(book: _Ledger, event: Mapping[str, Any], path: str) -> None:
    """Supply, withdraw, borrow and repay. The caller gives assets or shares; the contract finds the other."""
    kind, assets, shares, now = event["kind"], event["assets"], event["shares"], book.market
    supply_side, adds = kind in {"supply", "withdraw"}, kind in {"supply", "borrow"}
    totals = (now.supply_assets, now.supply_shares) if supply_side else (now.borrow_assets, now.borrow_shares)
    if kind in {"supply", "repay"}:
        fits = shares == shares_down(assets, *totals) or assets == assets_up(shares, *totals)
    else:
        fits = shares == shares_up(assets, *totals) or assets == assets_down(shares, *totals)
    if not fits:
        _missing(path, f"The assets and shares of this {kind} do not fit the totals before it")
    sign = 1 if adds else -1
    # The contract cuts a repayment that is one unit larger than the debt.
    after_assets = max(0, totals[0] + sign * assets) if kind == "repay" else totals[0] + sign * assets
    after_shares = totals[1] + sign * shares
    if after_assets < 0 or after_shares < 0:
        _missing(path, f"The {kind} is larger than the total")
    if supply_side:
        book.market = replace(now, supply_assets=after_assets, supply_shares=after_shares)
        book.position(event["account"], path, supply_shares=sign * shares)
    else:
        book.market = replace(now, borrow_assets=after_assets, borrow_shares=after_shares)
        book.position(event["account"], path, borrow_shares=sign * shares)
    if book.market.borrow_assets > book.market.supply_assets:
        _missing(path, f"After this {kind} more would be borrowed than supplied")


def _collateral(book: _Ledger, event: Mapping[str, Any], path: str) -> None:
    amount = event["assets"] if event["kind"] == "supply_collateral" else -event["assets"]
    book.collateral += amount
    book.position(event["account"], path, collateral=amount)


def _liquidation(book: _Ledger, event: Mapping[str, Any], path: str) -> None:
    now, repaid, shares = book.market, event["repaid_assets"], event["repaid_shares"]
    if repaid != assets_up(shares, now.borrow_assets, now.borrow_shares) or shares > now.borrow_shares:
        _missing(path, "The repaid assets and shares do not fit the totals before them")
    borrow, borrow_shares = max(0, now.borrow_assets - repaid), now.borrow_shares - shares
    lost, lost_shares = event["bad_debt_assets"], event["bad_debt_shares"]
    if lost != min(borrow, assets_up(lost_shares, borrow, borrow_shares)) or lost_shares > borrow_shares:
        _missing(path, "The bad debt does not fit the totals before it")
    book.market = replace(
        now,
        borrow_assets=borrow - lost,
        borrow_shares=borrow_shares - lost_shares,
        supply_assets=now.supply_assets - lost,
    )
    book.collateral -= event["seized"]
    book.bad_debt += lost
    held = book.position(
        event["account"], path, collateral=-event["seized"], borrow_shares=-shares - lost_shares
    )
    if held is not None and held["collateral"] and (lost or lost_shares):
        _missing(
            path,
            "The account still has collateral, so the contract would not write off its debt",
            {"collateral_left": str(held["collateral"])},
        )


def _apply(book: _Ledger, event: Mapping[str, Any], path: str) -> None:
    kind = event["kind"]
    book.counts[kind] = book.counts.get(kind, 0) + 1
    if kind == "accrue":
        return _accrual(book, event, path)
    if kind != "supply_collateral" and event["time"] != book.market.time:
        _missing(
            f"{path}.time", f"The contract adds interest just before a {kind}, and that event is not here"
        )
    if kind == "set_fee":
        book.market = replace(book.market, fee=event["fee"])
        return None
    if kind == "liquidate":
        return _liquidation(book, event, path)
    if kind in {"supply_collateral", "withdraw_collateral"}:
        return _collateral(book, event, path)
    return _flow(book, event, path)


def _in_history(values: Mapping[str, Any]) -> None:
    def wrong(path: str, message: str, hint: str) -> None:
        refuse("CLOCK_MISMATCH", path, message, hint)

    anchor, history, terminal = values["anchor"], values["history"], values["terminal"]
    now = int(values["observed_at"].timestamp())
    if history["from_block"] != anchor["block"] + 1 or history["to_block"] < anchor["block"]:
        wrong(
            "$.history.from_block",
            "The history does not continue from the anchor",
            "Start at the block after the anchor. For no blocks, end at the anchor block.",
        )
    last, clock = (anchor["block"], -1), anchor["time"]
    for i, event in enumerate(values["events"]):
        place = (event["block"], event["log"])
        if place == last:
            refuse("DUPLICATE", f"$.events[{i}]", "This event appears twice", "Give each event once.")
        if place < last or not history["from_block"] <= place[0] <= history["to_block"]:
            wrong(
                f"$.events[{i}]",
                "The event is out of order or outside the history",
                "Sort by block, then by log index.",
            )
        if event["time"] < clock or (event["time"] != clock and place[0] == last[0]):
            wrong(
                f"$.events[{i}].time",
                "The block times do not rise with the block numbers",
                "Read the time of each block from the chain.",
            )
        last, clock = place, event["time"]
    if terminal is not None and terminal["block"] != history["to_block"]:
        wrong(
            "$.terminal.block",
            "The state to compare with is from another block",
            "Read it at the end of the last block of the history.",
        )
    if max(clock, terminal["time"] if terminal is not None else 0) > now:
        wrong(
            "$.observed_at",
            "The history goes on after the time of observation",
            "Give the time when the last block was read.",
        )


def _positions(state: Mapping[str, Any], market: Market, path: str) -> dict[str, dict[str, int]]:
    found: dict[str, dict[str, int]] = {}
    for i, one in enumerate(state["positions"] or ()):
        if one["account"] in found:
            refuse("DUPLICATE", f"{path}.positions[{i}]", "This account appears twice", "Give it once.")
        found[one["account"]] = {k: v for k, v in one.items() if k != "account"}
        _backed(one, f"{path}.positions[{i}]")
    for name, whole in (("supply_shares", market.supply_shares), ("borrow_shares", market.borrow_shares)):
        if sum(one[name] for one in found.values()) > whole:
            refuse(
                "INCONSISTENT",
                f"{path}.positions",
                f"The positions have more than the whole market ({name})",
                "Read the positions and the totals at the same block.",
            )
    return found


def _residual(terminal: Mapping[str, Any], book: _Ledger) -> dict[str, Any]:
    """What was read at the end minus the replay."""
    result: dict[str, Any] = {
        name: terminal[name] - getattr(book.market, name)
        for name in _TOTALS_FIELDS
        if terminal[name] is not None
    }
    if terminal["rate_at_target"] is not None and book.rate is not None:
        result["rate_at_target"] = terminal["rate_at_target"] - book.rate
    if terminal["positions"]:
        read = _positions(terminal, _market(terminal, "$.terminal"), "$.terminal")
        result["positions"] = [
            {"account": a, **{k: read[a][k] - v for k, v in held.items()}}
            for a, held in book.positions.items()
            if a in read
        ]
    return result


def _differs(residual: Mapping[str, Any]) -> bool:
    rows = residual.get("positions", [])
    return any(v for k, v in residual.items() if k != "positions") or any(
        v for row in rows for k, v in row.items() if k != "account"
    )


def _replay(values: dict[str, Any]) -> Finding:
    scope = _scope(values)
    anchor, history, terminal = values["anchor"], values["history"], values["terminal"]
    start = _market(anchor, "$.anchor")
    _in_history(values)
    known = anchor["rate_at_target"]
    book = _Ledger(start, known, values["fee_recipient"], _positions(anchor, start, "$.anchor"))
    for i, event in enumerate(values["events"]):
        path = f"$.events[{i}]"
        _apply(book, event, path)
        now = book.market
        if max(now.supply_assets, now.supply_shares, now.borrow_shares) > MAX_TOTAL:
            _missing(path, "A total would not fit into the 128 bits of the contract")
    residual = None if terminal is None else _residual(terminal, book)
    unresolved = [
        "A missing event shows only when a later event does not fit, or in the state to compare with.",
        "A missing change of collateral shows only in a position that is followed.",
        "The value of the collateral and the health of a loan need a price, which is not part of this.",
    ]
    if known is None:
        unresolved.insert(
            0,
            "The rate at target was not given. So the rates come from the events and were not calculated.",
        )
    if residual is not None and _differs(residual):
        unresolved.insert(0, "The state that was read differs from the replay. One of the two is wrong.")
    end = book.market
    return Finding(
        output={
            **{name: getattr(end, name) for name in _TOTALS_FIELDS},
            "rate_at_target": book.rate,
            "utilization": Fraction(end.utilization, WAD),
            "interest_added": book.interest,
            "fee_shares_added": book.fee_shares,
            "bad_debt": book.bad_debt,
            "collateral_change": book.collateral,
            "positions": [
                {
                    "account": account,
                    **held,
                    "supply_assets": assets_down(held["supply_shares"], end.supply_assets, end.supply_shares),
                    "borrow_assets": assets_up(held["borrow_shares"], end.borrow_assets, end.borrow_shares),
                }
                for account, held in book.positions.items()
            ],
            "last_windows": book.windows,
        },
        scope={**scope, "at_end_of_block": history["to_block"], "last_accrual_time": end.time},
        assumptions=[f"No event is missing, because: {history['complete_because']}"],
        unresolved=unresolved,
        coverage={
            "anchor_block": anchor["block"],
            "blocks_since_anchor": history["to_block"] - anchor["block"],
            "events": len(values["events"]),
            "events_by_kind": book.counts,
            "rates_recalculated": book.counts.get("accrue", 0) if known is not None else 0,
        },
        residual=residual,
    )


# One accrual forward

_ACCRUE_FIELDS: Mapping[str, Field] = {
    **_MARKET_FIELDS,
    "state": Group("Stored state of the market.", _TOTALS_FIELDS),
    "rate_at_target": WholeRange(
        _RATE_AT_TARGET + " A range if it is only known roughly.", MIN_RATE, MAX_RATE
    ),
    "rate_time": Whole("Time to which the rate at target belongs, in seconds since 1970.", 0, 2**63),
    "to_time": Whole("Time of the next accrual, in seconds since 1970.", 0, 2**63),
}


def _fee_shares(market: Market, low: int, high: int) -> Range:
    """All possible fee shares when the interest is from ``low`` to ``high``.

    The exact number can fall by a rounding step when the interest rises. These ends allow for it.
    """

    def share(interest: int, less: int, more: int) -> int:
        fee = Fraction(interest * market.fee, WAD)
        assets = market.supply_assets + interest - fee + VIRTUAL_ASSETS + more
        return max(0, (fee - less) * (market.supply_shares + VIRTUAL_SHARES) // assets)

    return Range(Fraction(share(low, 1, 1)), Fraction(share(high, 0, 0)))


def _accrue(values: dict[str, Any]) -> Finding:
    scope = _scope(values)
    market = _market(values["state"], "$.state")
    to_time, observed = values["to_time"], int(values["observed_at"].timestamp())
    if market.time > observed:
        refuse(
            "CLOCK_MISMATCH",
            "$.state.time",
            "The state is later than the time of observation",
            "Give the time when the state was read.",
        )
    if values["rate_time"] != market.time:
        refuse(
            "CLOCK_MISMATCH",
            "$.rate_time",
            "The rate at target belongs to another time than the totals",
            "Both change at each accrual. Read them at the same block. A later rate would use the future.",
        )
    if to_time < market.time:
        refuse(
            "CLOCK_MISMATCH",
            "$.to_time",
            "The next accrual is before the state",
            "Give a time at or after the last accrual.",
        )
    seconds = to_time - market.time
    starts = values["rate_at_target"]
    (low_rate, low_end), (high_rate, high_end) = (curve(market.utilization, s, seconds) for s in starts)
    (one, low_interest, fee_one), (two, high_interest, _) = (
        accrue(market, to_time, rate) for rate in (low_rate, high_rate)
    )
    if max(two.supply_assets, one.supply_shares, two.supply_shares) > MAX_TOTAL:
        refuse(
            "UNSUPPORTED",
            "$.to_time",
            "A total would not fit into the 128 bits of the contract",
            "The contract would fail. Use an earlier time.",
        )

    def between(low: Fraction | int, high: Fraction | int) -> Range:
        return Range(Fraction(low), Fraction(high))

    fee_shares = (
        between(fee_one, fee_one)
        if low_interest == high_interest
        else _fee_shares(market, low_interest, high_interest)
    )
    return Finding(
        output={
            "next": {
                "time": to_time,
                "supply_assets": between(one.supply_assets, two.supply_assets),
                "supply_shares": between(
                    market.supply_shares + fee_shares.low, market.supply_shares + fee_shares.high
                ),
                "borrow_assets": between(one.borrow_assets, two.borrow_assets),
                "borrow_shares": market.borrow_shares,
                "fee": market.fee,
            },
            "rate_at_target": between(low_end, high_end),
            "interest": between(low_interest, high_interest),
            "fee_shares": fee_shares,
            "borrow_rate": between(low_rate, high_rate),
            "borrow_rate_yearly": between(_yearly(low_rate), _yearly(high_rate)),
            "utilization": Fraction(market.utilization, WAD),
            "next_utilization": between(Fraction(one.utilization, WAD), Fraction(two.utilization, WAD)),
        },
        scope={**scope, "from_time": market.time, "to_time": to_time},
        assumptions=[
            "Nothing changes the market between the two times: no supply, withdrawal, borrowing, repayment, "
            "liquidation, change of fee or earlier accrual."
        ],
        unresolved=["Whether something changes the market before the next accrual."]
        if to_time > observed
        else [],
        coverage={"seconds": seconds, "seconds_after_observation": max(0, to_time - observed)},
    )


# Hidden rate at target

_INVERSE_FIELDS: Mapping[str, Field] = {
    **_MARKET_FIELDS,
    "cutoff_time": Whole(
        "Refuse every window that ends after this time. Set it to the start of the period that you hold back "
        "for a test, so that nothing from that period can enter.",
        0,
        2**63,
    ),
    "windows": ListOf(
        "The times between accruals that follow each other. Each one starts where the one before it ends. "
        "morpho_replay gives the last ones as last_windows.",
        Group(
            "The time from one accrual to the next one.",
            {
                "from_time": _TIME,
                "to_time": _TIME,
                "supply_assets": WholeRange("Total supplied assets after the first accrual.", 0, MAX_TOTAL),
                "borrow_assets": WholeRange("Total borrowed assets after the first accrual.", 0, MAX_TOTAL),
                "seen": Kinds(
                    "What the second accrual showed.",
                    {
                        "rate": Group(
                            "The average borrow rate of its event.",
                            {"rate": Whole("Per second, times 10**18.", 0, MAX_BORROW_RATE)},
                        ),
                        "interest": Group(
                            "The interest that it added.",
                            {"interest": Whole("Raw units of the loan token.", 0, MAX_TOTAL)},
                        ),
                    },
                ),
            },
        ),
        1,
        5_000,
    ),
}
Ends = tuple[int, int]


@dataclass(frozen=True, slots=True)
class _Window:
    seconds: int
    utilization: Ends
    rate: Ends
    """All average borrow rates that fit what was seen."""

    def starts(self) -> Ends:
        """The rates at target at the start that fit. A higher utilization needs a lower one."""
        low, high = self.utilization
        return (
            first_at_least(lambda s: curve(high, s, self.seconds)[0], self.rate[0], MIN_RATE, MAX_RATE),
            first_at_least(lambda s: curve(low, s, self.seconds)[0], self.rate[1] + 1, MIN_RATE, MAX_RATE)
            - 1,
        )

    def end(self, start: Ends) -> Ends:
        return tuple(curve(u, s, self.seconds)[1] for u, s in zip(self.utilization, start, strict=True))  # type: ignore[return-value]

    def starts_for(self, end: Ends) -> Ends:
        """The starts from which the rate at target can get to one of these ends."""
        low, high = self.utilization
        return (
            first_at_least(lambda s: curve(high, s, self.seconds)[1], end[0], MIN_RATE, MAX_RATE),
            first_at_least(lambda s: curve(low, s, self.seconds)[1], end[1] + 1, MIN_RATE, MAX_RATE) - 1,
        )


def _window(one: Mapping[str, Any], path: str) -> _Window:
    seconds = one["to_time"] - one["from_time"]
    supply, borrow, seen = one["supply_assets"], one["borrow_assets"], one["seen"]
    if borrow[0] > supply[1]:
        refuse(
            "INCONSISTENT",
            f"{path}.borrow_assets",
            "More is borrowed than supplied",
            "Morpho never stores this. Read both totals from the same block.",
        )
    if seen["kind"] == "rate":
        rates = (seen["rate"], seen["rate"])
    else:
        interest = seen["interest"]
        rates = (
            first_at_least(lambda r: interest_on(borrow[1], r, seconds), interest, 0, MAX_BORROW_RATE),
            first_at_least(lambda r: interest_on(borrow[0], r, seconds), interest + 1, 0, MAX_BORROW_RATE)
            - 1,
        )
    low = borrow[0] * WAD // supply[1] if supply[1] else 0
    high = min(WAD, borrow[1] * WAD // supply[0]) if supply[0] else (WAD if supply[1] else 0)
    return _Window(seconds, (low, high), rates)


def _both(one: Ends, two: Ends, path: str) -> Ends:
    """The part that two ranges share."""
    low, high = max(one[0], two[0]), min(one[1], two[1])
    if low > high:
        refuse(
            "INCONSISTENT",
            path,
            "No rate at target explains this window together with the ones before it",
            "A window is missing, a total is from another block, or the market uses another curve.",
        )
    return low, high


def _in_order(values: Mapping[str, Any]) -> None:
    observed, cutoff, last = int(values["observed_at"].timestamp()), values["cutoff_time"], None
    for i, one in enumerate(values["windows"]):
        path = f"$.windows[{i}]"
        if one["to_time"] <= one["from_time"]:
            refuse(
                "CLOCK_MISMATCH",
                f"{path}.to_time",
                "The window has no length",
                "Interest needs time. Give two accruals at different times.",
            )
        if last is not None and one["from_time"] != last:
            refuse(
                "CLOCK_MISMATCH",
                f"{path}.from_time",
                "The window does not start where the one before it ends",
                "Every accrual changes the rate at target. Give all of them, in order, or use fewer windows.",
            )
        last = one["to_time"]
        if last > observed or (cutoff is not None and last > cutoff):
            refuse(
                "CLOCK_MISMATCH",
                f"{path}.to_time",
                "The window ends after the time of observation or after the cutoff",
                "A result that you want to test must not enter the estimate.",
            )


def _rate_at_target(values: dict[str, Any]) -> Finding:
    scope = _scope(values)
    _in_order(values)
    windows = [_window(one, f"$.windows[{i}]") for i, one in enumerate(values["windows"])]
    now: Ends = (MIN_RATE, MAX_RATE)
    starts: list[Ends] = []
    for i, one in enumerate(windows):
        starts.append(_both(now, one.starts(), f"$.windows[{i}].seen"))
        now = one.end(starts[-1])
    if all(start == (MIN_RATE, MAX_RATE) for start in starts):
        refuse(
            "UNIDENTIFIED",
            "$.windows",
            "Every possible rate at target explains these windows",
            "The interest is too small to show the rate. Use longer windows, a larger loan total or the rate "
            "of the event.",
        )
    first = now
    for one, start in zip(reversed(windows), reversed(starts), strict=True):
        first = _both(start, one.starts_for(first), "$.windows")
    exact = all(u.utilization[0] == u.utilization[1] for u in windows)
    whole: Sequence[Ends] = (now, first)
    end, begin = (Range(Fraction(low), Fraction(high)) for low, high in whole)
    return Finding(
        output={
            "rate_at_target": end,
            "time": values["windows"][-1]["to_time"],
            "rate_at_target_yearly": Range(_yearly(end.low), _yearly(end.high)),
            "at_first": {"rate_at_target": begin, "time": values["windows"][0]["from_time"]},
            "relative_width": (end.high - end.low) / end.low,
        },
        scope={**scope, "from_time": values["windows"][0]["from_time"]},
        assumptions=[
            "The windows are all the accruals between the first and the last time.",
            "The totals are the ones after the first accrual of each window and all changes at that time or "
            "later, until the next accrual.",
        ],
        unresolved=[]
        if exact
        else ["The utilization is only known as a range, so the answer covers every value in it."],
        coverage={
            "windows": len(windows),
            "seconds": values["windows"][-1]["to_time"] - values["windows"][0]["from_time"],
        },
    )


CAPABILITIES: tuple[Capability, ...] = (
    capability(
        "morpho_replay",
        version=2,
        validation="exact_protocol",
        about="The ledger of one Morpho market after a list of events, from a known state. Every rate, "
        "interest, share and bad debt is calculated again and compared with its event.",
        never="It does not prove that the list is complete, and it says nothing about prices, later "
        "liquidations or whether a loan is safe.",
        fields=_REPLAY_FIELDS,
        optional=("fee_recipient", "terminal"),
        work=_replay,
    ),
    capability(
        "morpho_accrue",
        validation="conditional_bounds",
        about="The next accrual of one Morpho market if nothing else happens before it: interest, rate, "
        "next totals and next rate at target.",
        never="It is not a forecast of the utilization or of what lenders and borrowers do.",
        fields=_ACCRUE_FIELDS,
        work=_accrue,
    ),
    capability(
        "morpho_rate_at_target",
        validation="conditional_bounds",
        about="All values of the hidden rate at target of one Morpho market that explain the rates or the "
        "interest of accruals that follow each other.",
        never="It is not a forecast, and it holds only for the one interest rate contract that is supported.",
        fields=_INVERSE_FIELDS,
        optional=("cutoff_time",),
        work=_rate_at_target,
    ),
)
