"""Boundaries and made-up Morpho markets. Made-up data proves the arithmetic, not the accuracy."""

import math
from fractions import Fraction
from typing import Any

import pytest
from helpers import CLOCKS, answer, change, ends, refused
from hypothesis import given, settings
from hypothesis import strategies as st

from bitcoin_lab.capabilities.morpho_math import (
    MAX_RATE,
    MIN_RATE,
    SPEED,
    TARGET,
    WAD,
    YEAR,
    curve,
    first_at_least,
)
from bitcoin_lab.domain.errors import LabError

Json = dict[str, Any]
SCOPE: Json = {
    **CLOCKS,
    "chain": "ethereum",
    "contract": "0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb",
    "irm": "0x870ac11d48b15db9a138cf899d20f13f79ba00bc",
    "market": "0x" + "1" * 64,
}
START = 1_600_000_000
"""Long before the time of observation in CLOCKS."""
RECIPIENT, *ACCOUNTS = ("0x" + d * 40 for d in "fabcd")
TOTALS = ("supply_assets", "supply_shares", "borrow_assets", "borrow_shares")


def cut(a: int, b: int, c: int) -> int:
    return a * b // c


def cut_up(a: int, b: int, c: int) -> int:
    return (a * b + c - 1) // c


class Chain:
    """The market as the contract runs it, written from the contract and not from the package.

    Only the interest rate curve is shared. Real events check that one.
    """

    def __init__(self, fee: int, target: int) -> None:
        self.t = dict.fromkeys(TOTALS, 0)
        self.time, self.updated, self.block, self.fee, self.target = START, START, 100, fee, target
        self.held = {a: dict.fromkeys(("supply_shares", "borrow_shares", "collateral"), 0) for a in self.who}
        self.events: list[Json] = []
        self.anchor: Json = {}

    who = (RECIPIENT, *ACCOUNTS)

    def note(self, kind: str, account: str | None = None, **numbers: int) -> None:
        event = {"kind": kind, "block": self.block, "log": len(self.events), "time": self.time}
        event |= {} if account is None else {"account": account}
        self.events.append(event | {k: str(v) for k, v in numbers.items()})

    def wait(self, seconds: int) -> None:
        self.time += seconds
        self.block += 1

    def accrue(self) -> None:
        seconds, t = self.time - self.updated, self.t
        if seconds == 0:
            return
        used = cut(t["borrow_assets"], WAD, t["supply_assets"]) if t["supply_assets"] else 0
        rate, self.target = curve(used, self.target, seconds)
        one = rate * seconds
        two = cut(one, one, 2 * WAD)
        interest = cut(t["borrow_assets"], one + two + cut(two, one, 3 * WAD), WAD)
        t["borrow_assets"] += interest
        t["supply_assets"] += interest
        fee = cut(interest, self.fee, WAD)
        shares = cut(fee, t["supply_shares"] + 10**6, t["supply_assets"] - fee + 1)
        self.held[RECIPIENT]["supply_shares"] += shares
        t["supply_shares"] += shares
        self.updated = self.time
        self.note("accrue", rate=rate, interest=interest, fee_shares=shares)

    def flow(self, kind: str, account: str, amount: int, *, in_shares: bool) -> None:
        self.accrue()
        side = "supply" if kind in {"supply", "withdraw"} else "borrow"
        assets_total, shares_total = self.t[f"{side}_assets"] + 1, self.t[f"{side}_shares"] + 10**6
        to_market = kind in {"supply", "repay"}
        if in_shares:
            shares = amount
            assets = (cut_up if to_market else cut)(shares, assets_total, shares_total)
        else:
            assets = amount
            shares = (cut if to_market else cut_up)(assets, shares_total, assets_total)
        sign = 1 if kind in {"supply", "borrow"} else -1
        after = self.t[f"{side}_assets"] + sign * assets
        if kind == "repay":
            after = max(0, after)
        held = self.held[account][f"{side}_shares"] + sign * shares
        other = self.t["borrow_assets"] if side == "supply" else after
        if held < 0 or after < 0 or other > (after if side == "supply" else self.t["supply_assets"]):
            return
        if kind == "borrow" and not self.held[account]["collateral"]:
            return
        self.t[f"{side}_assets"] = after
        self.t[f"{side}_shares"] += sign * shares
        self.held[account][f"{side}_shares"] = held
        self.note(kind, account, assets=assets, shares=shares)

    def collateral(self, account: str, amount: int) -> None:
        if amount < 0:
            self.accrue()
        left = self.held[account]["collateral"] + amount
        if left < 0 or (left == 0 and self.held[account]["borrow_shares"]):
            return
        self.held[account]["collateral"] += amount
        self.note("supply_collateral" if amount > 0 else "withdraw_collateral", account, assets=abs(amount))

    def liquidate(self, account: str, part: int, seized: int) -> None:
        """Repay ``part`` tenths of the debt. With no collateral left, the rest is bad debt."""
        self.accrue()
        held, t = self.held[account], self.t
        shares, seized = held["borrow_shares"] * part // 10, min(seized, held["collateral"])
        repaid = cut_up(shares, t["borrow_assets"] + 1, t["borrow_shares"] + 10**6)
        t["borrow_assets"] = max(0, t["borrow_assets"] - repaid)
        t["borrow_shares"] -= shares
        held["borrow_shares"] -= shares
        held["collateral"] -= seized
        lost = lost_shares = 0
        if held["collateral"] == 0:
            lost_shares = held["borrow_shares"]
            value = cut_up(lost_shares, t["borrow_assets"] + 1, t["borrow_shares"] + 10**6)
            lost = min(t["borrow_assets"], value)
            t["borrow_assets"] -= lost
            t["supply_assets"] -= lost
            t["borrow_shares"] -= lost_shares
            held["borrow_shares"] = 0
        numbers = {"repaid_assets": repaid, "repaid_shares": shares, "seized": seized}
        self.note("liquidate", account, **numbers, bad_debt_assets=lost, bad_debt_shares=lost_shares)

    def set_fee(self, fee: int) -> None:
        self.accrue()
        self.fee = fee
        self.note("set_fee", fee=fee)

    def totals(self) -> Json:
        return {"time": self.updated, **{k: str(v) for k, v in self.t.items()}, "fee": str(self.fee)}

    def state(self) -> Json:
        rows = [{"account": a, **{k: str(v) for k, v in one.items()}} for a, one in self.held.items()]
        return {
            "block": self.block,
            **self.totals(),
            "rate_at_target": str(self.target),
            "positions": rows,
        }

    def open(self) -> None:
        """Forget the past: the history starts at the next block."""
        self.anchor, self.events = self.state(), []
        self.wait(12)

    def call(self) -> Json:
        return {
            **SCOPE,
            "fee_recipient": RECIPIENT,
            "anchor": self.anchor,
            "history": {
                "from_block": self.anchor["block"] + 1,
                "to_block": self.block,
                "complete_because": "we made them",
            },
            "events": self.events,
            "terminal": self.state(),
        }


def small_market(fee: int = WAD // 10) -> Chain:
    """Every kind of event once or more, with a fee and a bad debt."""
    a, b, c, _ = ACCOUNTS
    chain = Chain(fee, MIN_RATE * 40)
    chain.flow("supply", a, 10**12, in_shares=False)
    chain.collateral(b, 5 * 10**8)
    chain.flow("borrow", b, 6 * 10**11, in_shares=False)
    chain.open()
    chain.collateral(c, 10**8)
    chain.flow("borrow", c, 10**11, in_shares=False)
    chain.wait(3600)
    chain.flow("supply", b, 10**11 + 7, in_shares=False)
    chain.flow("withdraw", a, 10**16, in_shares=True)
    chain.wait(86_400)
    chain.set_fee(WAD // 5)
    chain.collateral(b, -(10**8))
    chain.wait(1000)
    chain.flow("repay", b, 10**17, in_shares=True)
    chain.liquidate(c, 7, 10**8)
    chain.wait(500)
    chain.accrue()
    return chain


SMALL = small_market().call()


def spot(kind: str) -> int:
    return next(i for i, e in enumerate(SMALL["events"]) if e["kind"] == kind)


ACTS = ["supply", "supply", "borrow", "borrow", "withdraw", "repay", "liquidate", "fee"]
ACTS += ["collateral", "collateral", "wait", "wait"]


@st.composite
def chains(draw: st.DrawFn) -> Chain:
    fees = st.sampled_from([0, 1, WAD // 100, WAD // 10, WAD // 4])
    chain = Chain(draw(fees), draw(st.integers(MIN_RATE, MAX_RATE)))
    unit = 10 ** draw(st.integers(0, 20))
    amounts = st.integers(1, 1000).map(lambda n: n * unit)
    people = st.sampled_from(ACCOUNTS)

    def act() -> None:
        kind = draw(st.sampled_from(ACTS))
        who = draw(people)
        if kind == "wait":
            chain.wait(draw(st.sampled_from([1, 12, 600, 86_400, 3_000_000])))
        elif kind == "fee":
            chain.set_fee(draw(fees))
        elif kind == "collateral":
            chain.collateral(who, draw(st.sampled_from([1, 1, -1])) * draw(amounts))
        elif kind == "liquidate":
            chain.liquidate(who, draw(st.integers(0, 10)), draw(amounts))
        else:
            in_shares = draw(st.booleans())
            if kind == "borrow" and not chain.held[who]["collateral"]:
                chain.collateral(who, draw(amounts))
            # A repayment or withdrawal of everything is where the rounding is closest to the edge.
            side = "supply" if kind in {"supply", "withdraw"} else "borrow"
            whole = chain.held[who][f"{side}_shares"]
            if in_shares and whole and draw(st.booleans()):
                chain.flow(kind, who, whole, in_shares=True)
            else:
                chain.flow(kind, who, draw(amounts) * (10**6 if in_shares else 1), in_shares=in_shares)

    chain.flow("supply", ACCOUNTS[0], draw(amounts), in_shares=False)
    for _ in range(draw(st.integers(0, 6))):
        act()
    chain.open()
    for _ in range(draw(st.integers(0, 14))):
        act()
    return chain


# Curve


@given(
    st.integers(0, WAD),
    st.integers(0, WAD),
    st.integers(MIN_RATE, MAX_RATE),
    st.integers(MIN_RATE, MAX_RATE),
    st.integers(1, 10 * YEAR),
)
def test_more_use_or_a_higher_start_never_lowers_a_rate(u: int, v: int, s: int, t: int, seconds: int) -> None:
    low, high = curve(min(u, v), min(s, t), seconds), curve(max(u, v), max(s, t), seconds)
    assert low[0] <= high[0]
    assert low[1] <= high[1]
    assert MIN_RATE <= low[1] <= high[1] <= MAX_RATE


@given(st.integers(0, WAD), st.integers(10**8, 10**10), st.integers(1, 30 * 86_400))
def test_the_curve_is_the_published_formula(used: int, start: int, seconds: int) -> None:
    """The contract approximates exp, so it differs from the formula by less than about 1%."""
    error = (used - TARGET) / (WAD - TARGET if used > TARGET else TARGET)
    end = start * math.exp(SPEED / WAD * error * seconds)
    shape = 1 + error * (3 if error > 0 else 0.75)
    average, last = curve(used, start, seconds)
    if MIN_RATE * 1.02 < end < MAX_RATE * 0.98:
        assert last == pytest.approx(end, rel=0.011)
        middle = start * math.exp(SPEED / WAD * error * seconds / 2)
        assert average == pytest.approx(shape * (start + end + 2 * middle) / 4, rel=0.011)


def test_at_the_target_the_rate_stands_still() -> None:
    assert curve(TARGET, 10**9, YEAR) == (10**9, 10**9)
    assert curve(WAD, 10**9, 1)[0] == pytest.approx(4 * 10**9, rel=1e-5)
    assert curve(0, 10**9, 1)[0] == pytest.approx(10**9 / 4, rel=1e-5)


@given(st.integers(0, 60), st.integers(0, 60), st.integers(1, 5))
def test_first_at_least(goal: int, high: int, step: int) -> None:
    found = first_at_least(lambda x: x // step, goal, 0, high)
    assert found == next((x for x in range(high + 1) if x // step >= goal), high + 1)


# Replay


def test_a_history_with_every_kind_of_event() -> None:
    result = answer("morpho_replay", SMALL)
    kinds = "accrue supply withdraw borrow repay supply_collateral withdraw_collateral liquidate set_fee"
    assert set(result["coverage"]["events_by_kind"]) == set(kinds.split())
    assert int(result["output"]["fee_shares_added"]) > 0
    assert int(result["output"]["bad_debt"]) > 0
    assert_no_residual(result)


def assert_no_residual(result: Json) -> None:
    residual = dict(result["residual"])
    rows = residual.pop("positions")
    assert set(residual.values()) == {"0"}
    assert len(rows) == 5
    assert {v for row in rows for k, v in row.items() if k != "account"} == {"0"}


@settings(max_examples=60, deadline=None)
@given(chains())
def test_the_replay_is_what_the_contract_does(chain: Chain) -> None:
    call = chain.call()
    assert_no_residual(answer("morpho_replay", call))
    blind = change(call, "anchor", {k: v for k, v in call["anchor"].items() if k != "rate_at_target"})
    result = answer("morpho_replay", blind)
    assert result["output"]["rate_at_target"] is None
    assert all(result["output"][k] == call["terminal"][k] for k in TOTALS)


def test_a_wrong_end_is_shown_and_not_corrected() -> None:
    supply = int(SMALL["terminal"]["supply_assets"])
    result = answer("morpho_replay", change(SMALL, "terminal.supply_assets", str(supply + 5)))
    assert result["residual"]["supply_assets"] == "5"
    assert result["output"]["supply_assets"] == str(supply)
    assert "differs" in result["unresolved"][0]


def without(call: Json, place: int) -> Json:
    return {**call, "events": call["events"][:place] + call["events"][place + 1 :]}


@pytest.mark.parametrize("kind", ["accrue", "supply", "withdraw", "borrow", "repay", "liquidate", "set_fee"])
def test_a_missing_event_is_refused(kind: str) -> None:
    assert refused("morpho_replay", without(SMALL, spot(kind))).code == "INCONSISTENT"


@pytest.mark.parametrize(
    ("path", "value", "code"),
    [
        ("irm", "0x" + "2" * 40, "UNSUPPORTED"),
        ("contract", "0x" + "2" * 40, "UNSUPPORTED"),
        ("chain", "base", "UNSUPPORTED"),
        ("contract", SCOPE["contract"].upper(), "INVALID_INPUT"),
        ("history.from_block", 90, "CLOCK_MISMATCH"),
        ("history.to_block", 101, "CLOCK_MISMATCH"),
        ("terminal.block", 101, "CLOCK_MISMATCH"),
        ("observed_at", "2020-01-01T00:00:00Z", "CLOCK_MISMATCH"),
        ("anchor.supply_assets", "1", "INCONSISTENT"),
        ("anchor.fee", str(WAD), "INVALID_INPUT"),
        ("anchor.time", True, "INVALID_INPUT"),
        ("events.1.time", START, "CLOCK_MISMATCH"),
        ("events", SMALL["events"][::-1], "CLOCK_MISMATCH"),
        ("events", [e for e in SMALL["events"] for _ in "12"], "DUPLICATE"),
        ("anchor.positions.1.account", RECIPIENT, "DUPLICATE"),
        ("anchor.positions.1.supply_shares", str(10**30), "INCONSISTENT"),
        ("anchor.positions.2.collateral", "1", "INCONSISTENT"),
        ("anchor.rate_at_target", str(MIN_RATE * 41), "INCONSISTENT"),
    ],
)
def test_replay_refusals(path: str, value: Any, code: str) -> None:
    assert refused("morpho_replay", change(SMALL, path, value)).code == code


def until(place: int) -> Json:
    """The small history, cut off after one event. It has no end state to compare with."""
    events = SMALL["events"][: place + 1]
    cut_off = {k: v for k, v in SMALL.items() if k != "terminal"}
    return {**cut_off, "events": events, "history": {**SMALL["history"], "to_block": events[-1]["block"]}}


def test_no_bad_debt_while_the_account_has_collateral() -> None:
    """The contract writes debt off only when nothing is left to seize. The reviewer found this gap."""
    place = spot("liquidate")
    call = until(place)
    assert int(answer("morpho_replay", call)["output"]["bad_debt"]) > 0
    less = change(call, f"events.{place}.seized", str(int(call["events"][place]["seized"]) - 1))
    error = refused("morpho_replay", less)
    assert (error.code, error.field) == ("INCONSISTENT", f"$.events[{place}]")
    assert error.details["collateral_left"] == "1"
    # Without the account, nobody can know how much it had.
    rows = [r for r in less["anchor"]["positions"] if r["account"] != call["events"][place]["account"]]
    assert int(answer("morpho_replay", change(less, "anchor.positions", rows))["output"]["bad_debt"]) > 0


def test_no_debt_without_collateral() -> None:
    debt = next(i for i, r in enumerate(SMALL["anchor"]["positions"]) if int(r["borrow_shares"]))
    for part in ("anchor", "terminal"):
        error = refused("morpho_replay", change(SMALL, f"{part}.positions.{debt}.collateral", "0"))
        assert (error.code, error.field) == ("INCONSISTENT", f"$.{part}.positions[{debt}]")
    # The first loan of an account whose new collateral was left out.
    place = spot("supply_collateral")
    assert SMALL["events"][place + 2]["kind"] == "borrow"
    assert refused("morpho_replay", without(SMALL, place)).field == f"$.events[{place + 1}]"


def test_positions_need_their_accounts_and_the_fee_recipient() -> None:
    error = refused("morpho_replay", {k: v for k, v in SMALL.items() if k != "fee_recipient"})
    assert (error.code, error.field) == ("UNIDENTIFIED", "$.fee_recipient")
    nameless = [{k: v for k, v in e.items() if k != "account"} for e in SMALL["events"]]
    assert refused("morpho_replay", {**SMALL, "events": nameless}).code == "UNIDENTIFIED"
    free = {**SMALL, "events": nameless, "anchor": {**SMALL["anchor"], "positions": []}}
    assert answer("morpho_replay", free)["output"]["positions"] == []


# One accrual forward, and the hidden rate


def forward(chain: Chain, target: Any, seconds: int) -> Json:
    return {
        **SCOPE,
        "state": chain.totals(),
        "rate_at_target": target,
        "rate_time": chain.updated,
        "to_time": chain.updated + seconds,
    }


@settings(max_examples=60, deadline=None)
@given(chains(), st.integers(1, 5_000_000), st.integers(0, 10**9), st.integers(0, 10**9))
def test_the_next_accrual_is_inside_its_range(chain: Chain, seconds: int, less: int, more: int) -> None:
    chain.accrue()
    known = answer("morpho_accrue", forward(chain, str(chain.target), seconds))["output"]
    wide = {
        "low": str(max(MIN_RATE, chain.target - less)),
        "high": str(min(MAX_RATE, chain.target + more)),
    }
    unsure = answer("morpho_accrue", forward(chain, wide, seconds))["output"]
    chain.wait(seconds)
    chain.accrue()
    truth, event = chain.totals(), chain.events[-1]
    assert known["next"] == {k: str(v) for k, v in truth.items()}
    assert known["rate_at_target"] == str(chain.target)
    assert (known["interest"], known["fee_shares"]) == (event["interest"], event["fee_shares"])
    pairs = [(unsure["next"][k], truth[k]) for k in TOTALS]
    pairs += [(unsure["interest"], event["interest"]), (unsure["fee_shares"], event["fee_shares"])]
    pairs += [(unsure["rate_at_target"], chain.target), (unsure["borrow_rate"], event["rate"])]
    for found, true in pairs:
        low, high = ends(found)
        assert low <= Fraction(true) <= high


@settings(max_examples=60, deadline=None)
@given(chains(), st.sampled_from(["rate", "interest"]))
def test_the_hidden_rate_is_inside_its_range(chain: Chain, seen: str) -> None:
    chain.accrue()
    windows = answer("morpho_replay", chain.call())["output"]["last_windows"]
    if not windows:
        return
    if seen == "interest":
        accruals = [e for e in chain.events if e["kind"] == "accrue"][-len(windows) :]
        shown = [{"kind": "interest", "interest": e["interest"]} for e in accruals]
        windows = [{**w, "seen": one} for w, one in zip(windows, shown, strict=True)]
    try:
        found = answer("morpho_rate_at_target", {**SCOPE, "windows": windows})["output"]
    except LabError as error:
        assert error.code == "UNIDENTIFIED"
        return
    low, high = ends(found["rate_at_target"])
    assert low <= chain.target <= high
    assert int(found["time"]) == chain.updated
