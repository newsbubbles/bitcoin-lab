"""The pool calculations on every event of three real pools, and on a state that another service read."""

import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import pytest
from helpers import answer, ends
from pool_records import POOLS, Trade, history, trades

from bitcoin_lab.domain.errors import LabError

NAMES = ("source", "observed_at", "available_at", "chain", "pool", "fee", "tick_spacing")
NEAR = Fraction(1, 100)


def each(*expected: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    return [(name, *values) for name, values in zip(POOLS, expected, strict=True)]


@pytest.mark.parametrize(("name", "swaps", "positions"), each((1596, 40), (528, 76), (607, 67)))
def test_every_event_fits_and_the_end_is_right(name: str, swaps: int, positions: int) -> None:
    """Another service read the end."""
    result = answer("pool_replay", history(name))
    assert set(result["residual"].values()) == {"0"}
    assert int(result["coverage"]["swaps_recalculated"]) == swaps
    assert int(result["coverage"]["positions_recalculated"]) == positions
    assert result["coverage"]["swaps_by_way"]["event_only"] == "0"


def replayed(name: str, events: list[dict[str, Any]]) -> str:
    try:
        result = answer("pool_replay", {**history(name), "events": events})
    except LabError as error:
        return error.code
    return "unseen" if set(result["residual"].values()) == {"0"} else "residual"


@pytest.mark.parametrize(("name", "unseen"), each((6,), (12,), (9,)))
def test_a_missing_swap_is_seen_but_a_missing_position_often_is_not(name: str, unseen: int) -> None:
    events, chance = history(name)["events"], random.Random(1)
    gone = chance.sample([i for i, e in enumerate(events) if e["kind"] == "swap"], 20)
    assert {replayed(name, events[:i] + events[i + 1 :]) for i in gone} == {"INCONSISTENT"}
    gone = chance.sample([i for i, e in enumerate(events) if e["kind"] != "swap"], 20)
    assert [replayed(name, events[:i] + events[i + 1 :]) for i in gone].count("unseen") == unseen


# Hidden liquidity. The liquidity in the event is the truth, and the calculation never gets it.


@dataclass
class Score:
    asked: int = 0
    answered: int = 0
    held: int = 0
    near: int = 0
    """The middle of the range is within 1%."""
    last_near: int = 0
    """The simple rival: the liquidity that the swap before this one reported."""


def scores(*expected: tuple[int, ...]) -> list[tuple[str, Score]]:
    return [(name, Score(*values)) for name, values in zip(POOLS, expected, strict=True)]


def score(name: str, *, listed: bool, before: bool = False) -> Score:
    past, result = history(name), Score()
    for trade in trades(name):
        call = {
            **{k: past[k] for k in NAMES},
            "direction": "token0_in" if trade.down else "token1_in",
            "amount_in": str(trade.paid),
            "amount_out": str(trade.received),
            "price_before": str(trade.before.price),
            "price_after": str(trade.after.price),
        }
        if listed:
            call["crossed_ticks"] = trade.passed
        if before:
            call["liquidity_before"] = str(trade.before.liquidity)
        result.asked += 1
        try:
            found = answer("pool_segment_liquidity", call)["output"]["liquidity_after"]
        except LabError as error:
            assert error.code == "UNIDENTIFIED"
            continue
        (low, high), true = ends(found), trade.after.liquidity
        result.answered += 1
        result.held += low <= true <= high
        result.near += abs((low + high) / 2 - true) <= NEAR * true
        result.last_near += abs(trade.last_reported - true) <= NEAR * true
    return result


@pytest.mark.parametrize(
    ("name", "expected"),
    scores((1596, 1241, 1241, 1241, 1234), (528, 517, 517, 517, 517), (607, 592, 592, 592, 591)),
)
def test_hidden_liquidity_without_a_list_of_ticks(name: str, expected: Score) -> None:
    assert score(name, listed=False) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    scores((1596, 1596, 1596, 1539, 1535), (528, 528, 528, 524, 520), (607, 607, 607, 606, 591)),
)
def test_hidden_liquidity_with_the_list_of_ticks(name: str, expected: Score) -> None:
    assert score(name, listed=True) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    scores((1596, 1596, 1596, 1582, 1535), (528, 528, 528, 527, 520), (607, 607, 607, 607, 591)),
)
def test_hidden_liquidity_with_the_liquidity_before(name: str, expected: Score) -> None:
    assert score(name, listed=True, before=True) == expected


# Quote


def quoted(name: str, trade: Trade) -> int:
    ticks = trade.ticks
    state = {
        "block": 26_700_000,
        "price": str(trade.before.price),
        "tick": trade.before.tick,
        "liquidity": str(trade.before.liquidity),
        "ticks_from": ticks.low,
        "ticks_to": ticks.high,
        "ticks": [{"tick": t, "gross": str(ticks.gross[t]), "net": str(ticks.net[t])} for t in ticks.ticks],
    }
    direction = "token0_in" if trade.down else "token1_in"
    call = {**{k: history(name)[k] for k in NAMES}, "state": state, "direction": direction}
    result = answer("pool_quote", {**call, "exact": "in", "amount": str(trade.paid)})
    return int(result["output"]["amount_out"])


@pytest.mark.parametrize(("name", "sample", "same"), each((40, 38), (13, 13), (15, 15)))
def test_quotes_are_what_real_trades_got(name: str, sample: int, same: int) -> None:
    """The simple rival, the price before the trade less the fee, misses by up to 0.1%."""
    kept = 1 - Fraction(history(name)["fee"], 10**6)
    exact, rival = 0, []
    for i, trade in enumerate(trades(name)):
        if i % 40 == 20:
            got = quoted(name, trade)
            exact += got == trade.received
            # A trade that fixed the other side, or had a price limit, can differ in the last digits.
            assert abs(got - trade.received) <= Fraction(trade.received, 10**8)
            spot = Fraction(trade.before.price**2, 2**192)
            plain = trade.paid * kept * (spot if trade.down else 1 / spot)
            rival.append(abs(plain / trade.received - 1))
    assert (len(rival), exact) == (sample, same)
    assert 0 < sum(rival) / len(rival) < Fraction(15, 10**5)
    assert max(rival) < Fraction(11, 10**4)
