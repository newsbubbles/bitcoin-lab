"""The Morpho calculations on every event of five real markets, and on a state that another service read."""

import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import pytest
from helpers import answer, ends
from morpho_records import MARKETS, SCOPE, Step, history, steps

from bitcoin_lab.capabilities.morpho_math import interest_on
from bitcoin_lab.domain.errors import LabError

Json = dict[str, Any]
BUSY = MARKETS[:3]
FLOWS = {"supply", "withdraw", "borrow", "repay", "liquidate"}
COLLATERAL = {"supply_collateral", "withdraw_collateral"}


def each(names: tuple[str, ...], *expected: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    return [(name, *values) for name, values in zip(names, expected, strict=True)]


def differences(result: Json) -> set[str]:
    residual = dict(result["residual"] or {})
    rows = residual.pop("positions", [])
    return {*residual.values(), *(v for row in rows for k, v in row.items() if k != "account")}


@pytest.mark.parametrize(
    ("name", "events", "accruals", "accounts"),
    each(MARKETS, (1137, 488, 72), (755, 326, 63), (319, 125, 54), (4, 2, 2), (105, 35, 36)),
)
def test_every_event_fits_and_the_end_is_right(name: str, events: int, accruals: int, accounts: int) -> None:
    """Another service read the end. Every rate is calculated from the state before it."""
    result = answer("morpho_replay", history(name))
    assert differences(result) == {"0"}
    assert len(result["residual"]) == 8
    assert len(result["residual"]["positions"]) == accounts
    assert int(result["coverage"]["events"]) == events
    assert int(result["coverage"]["rates_recalculated"]) == accruals
    assert steps(name)[-1].next_target == int(result["output"]["rate_at_target"])


@pytest.mark.parametrize(("name", "lost"), each(MARKETS[3:], (1_181_253_926_430,), (290_159_620_604,)))
def test_large_bad_debts(name: str, lost: int) -> None:
    """In raw units of USDC, which has 6 decimals."""
    assert int(answer("morpho_replay", history(name))["output"]["bad_debt"]) == lost


def replayed(call: Json) -> str:
    """Unseen means that neither a later event nor the state at the end shows it."""
    try:
        return "unseen" if differences(answer("morpho_replay", call)) <= {"0"} else "residual"
    except LabError as error:
        return error.code


@pytest.mark.parametrize("name", BUSY)
def test_a_missing_event_is_seen_but_missing_collateral_needs_the_end(name: str) -> None:
    past, chance = history(name), random.Random(1)
    events, endless = past["events"], {k: v for k, v in past.items() if k != "terminal"}

    def results(call: Json, kinds: set[str]) -> list[str]:
        gone = chance.sample([i for i, e in enumerate(events) if e["kind"] in kinds], 10)
        return [replayed({**call, "events": events[:i] + events[i + 1 :]}) for i in gone]

    assert set(results(endless, {"accrue"})) == {"INCONSISTENT"}
    assert set(results(endless, FLOWS)) == {"INCONSISTENT"}
    assert "unseen" not in results(past, COLLATERAL)
    assert results(endless, COLLATERAL).count("unseen") >= 8


# The hidden rate at target. The stored one is the truth, and the calculation never gets it.


def rate_from(name: str, windows: list[Json], cutoff: int) -> Json:
    call = {**{k: history(name)[k] for k in SCOPE}, "windows": windows, "cutoff_time": cutoff}
    return dict(answer("morpho_rate_at_target", call)["output"])


@pytest.mark.parametrize("name", MARKETS)
@pytest.mark.parametrize(("seen", "width"), [["rate", 0], ["interest", Fraction(1, 10**6)]])
def test_one_accrual_shows_the_hidden_rate(name: str, seen: str, width: Fraction) -> None:
    for step in steps(name):
        found = rate_from(name, [step.window(seen)], step.to_time)
        low, high = ends(found["rate_at_target"])
        assert low <= step.next_target <= high
        assert ends(found["relative_width"])[1] <= width
        low, high = ends(found["at_first"]["rate_at_target"])
        assert low <= step.target <= high


@dataclass
class Score:
    answered: int
    held: int
    exact: int
    error: str
    """Mean error of the middle of the range, as a part of the real interest."""
    last_rate_error: str
    """The simple rival: the last average borrow rate stays."""


def next_interest(name: str, step: Step, rate: Any, to_time: int) -> tuple[Fraction, Fraction]:
    state = {
        "time": step.from_time,
        "supply_assets": str(step.supply_assets),
        "supply_shares": str(step.supply_shares),
        "borrow_assets": str(step.borrow_assets),
        "borrow_shares": str(step.borrow_shares),
        "fee": "0",
    }
    call = {k: history(name)[k] for k in SCOPE} | {"state": state, "rate_at_target": rate}
    return ends(
        answer("morpho_accrue", {**call, "rate_time": step.from_time, "to_time": to_time})["output"][
            "interest"
        ]
    )


def held_back(name: str, past: int, hours: int) -> Score:
    """Forecast the interest from the ``past`` accruals before it. With hours = 0, up to the next accrual.

    Longer forecasts do not overlap, and end at the first accrual after the given time. Their truth is the
    growth of the debt per share, so that new loans in between do not count as interest.
    """
    all_steps, i = steps(name), past
    count = held = exact = 0
    error = rival = Fraction(0)
    while i < len(all_steps):
        now, goal = all_steps[i], all_steps[i].from_time + 3600 * hours
        last = next((j for j in range(i, len(all_steps)) if all_steps[j].to_time >= goal), None)
        if last is None:
            break
        growth = Fraction(1)
        for step in all_steps[i : last + 1]:
            growth *= 1 + Fraction(step.interest, step.borrow_assets)
        true, end = (growth - 1) * now.borrow_assets, all_steps[last].to_time
        windows = [step.window("interest") for step in all_steps[i - past : i]]
        rate = rate_from(name, windows, now.from_time)["rate_at_target"]
        low, high = next_interest(name, now, rate, end)
        count, held, exact = count + 1, held + (low <= true <= high), exact + (low == high == true)
        error += abs((low + high) / 2 / true - 1)
        simple = interest_on(now.borrow_assets, all_steps[i - 1].rate, end - now.from_time)
        rival += abs(simple / true - 1)
        i = last + 1
    return Score(count, held, exact, f"{float(error / count):.1e}", f"{float(rival / count):.1e}")


@pytest.mark.parametrize(
    ("name", "expected"),
    each(
        BUSY,
        (Score(482, 482, 382, "1.3e-09", "1.6e-02"),),
        (Score(320, 320, 268, "1.1e-09", "3.7e-02"),),
        (Score(119, 119, 119, "0.0e+00", "2.5e-02"),),
    ),
)
def test_the_next_accrual_from_the_past_only(name: str, expected: Score) -> None:
    assert held_back(name, 6, 0) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    each(
        BUSY,
        (Score(30, 0, 0, "5.6e-02", "5.7e-02"),),
        (Score(55, 2, 2, "3.8e-02", "4.9e-02"),),
        (Score(33, 8, 8, "1.9e-02", "1.7e-02"),),
    ),
)
def test_an_hour_ahead_the_market_moves_and_the_answer_is_hardly_better(name: str, expected: Score) -> None:
    """The only exact answers are the hours in which nothing happened."""
    assert held_back(name, 24, 1) == expected
