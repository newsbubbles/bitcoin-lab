"""Rules that must hold for any market and any inputs, not only for the original's scenarios.

Hypothesis picks the cases. ``derandomize`` makes the choice the same on every run and machine.
"""

import json
from dataclasses import replace

from hypothesis import given, settings
from hypothesis import strategies as st

from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.parameters import DEFAULTS, INTEGER_PARAMETERS, PARAMETERS
from bitcoin_lab.domain.state import MAX_SUPPLY_BTC, ROUNDING_BTC, DayInputs, Snapshot
from bitcoin_lab.engine.scenario import initialize
from bitcoin_lab.engine.step import Trajectory, run, step

settings.register_profile("fixed", derandomize=True, deadline=None, max_examples=120)
settings.load_profile("fixed")

MECHANISM_NAMES = [
    "depth",
    "ex0",
    "liquidity",
    "refill",
    "fragility",
    "leak",
    "miner",
    "lev",
    "hedge",
    "feedback",
    "noise",
    "price0",
    "rc0",
    "oi0",
    "net0",
    "seed",
]


@st.composite
def snapshots(draw: st.DrawFn, **fixed: float) -> Snapshot:
    values = {}
    for name in MECHANISM_NAMES:
        spec = PARAMETERS[name]
        kind = (
            st.integers(int(spec.minimum), int(spec.maximum)).map(float)
            if name in INTEGER_PARAMETERS
            else st.floats(spec.minimum, spec.maximum)
        )
        values[name] = draw(kind)
    return initialize({**DEFAULTS, **values, **fixed})


money = st.floats(-2000, 2000)
inputs = st.builds(
    DayInputs,
    day=st.just(1),
    etf_usd_m=money,
    treasury_usd_m=money,
    otc_usd_m=money,
    active_usd_m=money,
    sticky_usd_m=money,
    expectation_usd_m=money,
    long_usd_m=st.floats(0, 2000),
    short_usd_m=st.floats(0, 2000),
    issuance_btc=st.floats(0, 5000),
    deposit_btc=st.floats(-50000, 50000),
    rotation_btc=st.floats(0, 50000),
)
schedules = st.lists(inputs, min_size=2, max_size=12).map(
    lambda days: [replace(d, day=i) for i, d in enumerate(days, 1)]
)


@given(snapshots(), schedules)
def test_coins_are_conserved_and_bounded(start: Snapshot, schedule: list[DayInputs]) -> None:
    for snapshot, receipt in run(start, schedule).steps:
        s = snapshot.state
        assert abs(s.ledger_error_btc) <= ROUNDING_BTC
        assert min(s.holdings_btc) >= -ROUNDING_BTC
        assert s.supply_btc <= MAX_SUPPLY_BTC
        assert -ROUNDING_BTC <= s.exchange_btc <= s.supply_btc + ROUNDING_BTC
        assert 0 <= s.vulnerable_long_share <= 1
        assert receipt.issued_btc >= 0
        assert all(t.btc >= 0 for t in receipt.transfers)


@given(snapshots(), schedules)
def test_realized_cap_is_holdings_at_cost(start: Snapshot, schedule: list[DayInputs]) -> None:
    for snapshot, _ in run(start, schedule).steps:
        s = snapshot.state
        at_cost = sum(h * b for h, b in zip(s.holdings_btc, s.cost_basis_usd, strict=True))
        assert abs(at_cost - s.realized_cap_usd) <= 1e-9 * s.realized_cap_usd


@given(snapshots(), schedules)
def test_every_change_of_owner_is_in_the_receipt(start: Snapshot, schedule: list[DayInputs]) -> None:
    before = start
    for snapshot, receipt in run(start, schedule).steps:
        expected = before.state.holdings_btc._asdict()
        expected["miner"] += receipt.issued_btc
        for t in receipt.transfers:
            expected[t.source] -= t.btc
            expected[t.target] += t.btc
        for owner, btc in snapshot.state.holdings_btc._asdict().items():
            assert abs(btc - expected[owner]) <= ROUNDING_BTC
        before = snapshot


@given(snapshots(), schedules, st.data())
def test_a_saved_market_continues_exactly(
    start: Snapshot, schedule: list[DayInputs], data: st.DataObject
) -> None:
    whole = run(start, schedule)
    cut = data.draw(st.integers(0, len(schedule)))
    first = run(start, schedule[:cut])
    text = dumps(first.end.to_dict())
    restored = Snapshot.from_dict(json.loads(text))
    second = run(restored, schedule[cut:])
    assert first.steps + second.steps == whole.steps
    assert run(start, schedule) == whole


@given(snapshots(), schedules, inputs)
def test_forks_share_nothing_but_the_past(
    start: Snapshot, schedule: list[DayInputs], other: DayInputs
) -> None:
    root = run(start, schedule[:-1]).end
    saved = dumps(root.to_dict())
    last = schedule[-1]
    a = step(root, last)
    b = step(root, replace(other, day=last.day))
    assert dumps(root.to_dict()) == saved
    assert step(root, last) == a
    assert a.receipt.draws == b.receipt.draws, "paired branches must see the same random numbers"
    assert a.snapshot.rng == b.snapshot.rng


QUIET = {"noise": 0.0, "feedback": 0.0, "miner": 0.0, "leak": 0.0}


def quiet_step(start: Snapshot, **requests: float) -> tuple[Snapshot, float]:
    result = step(start, DayInputs(day=1, **requests))
    return result.snapshot, result.snapshot.state.price_usd / start.state.price_usd - 1


@given(snapshots(**QUIET), money)
def test_otc_without_leakage_moves_owners_not_price(start: Snapshot, usd_m: float) -> None:
    after, move = quiet_step(start, otc_usd_m=usd_m)
    assert abs(move) < 1e-12
    change = after.state.holdings_btc.inst - start.state.holdings_btc.inst
    assert abs(change - usd_m * 1e6 / start.state.price_usd) < ROUNDING_BTC


@given(snapshots(**QUIET), st.floats(-50000, 50000))
def test_custody_moves_neither_owners_nor_price(start: Snapshot, btc: float) -> None:
    after, move = quiet_step(start, deposit_btc=btc)
    assert abs(move) < 1e-12
    assert after.state.holdings_btc == start.state.holdings_btc
    assert after.state.realized_cap_usd == start.state.realized_cap_usd


@given(snapshots(**QUIET), st.floats(0, 50000))
def test_rotation_changes_cost_not_owners_or_price(start: Snapshot, btc: float) -> None:
    after, move = quiet_step(start, rotation_btc=btc)
    assert abs(move) < 1e-12
    assert after.state.holdings_btc == start.state.holdings_btc


@given(st.floats(25, 2000), st.floats(1.01, 4), st.floats(1, 500), st.sampled_from([-1, 1]))
def test_a_deeper_book_moves_less(depth: float, factor: float, usd_m: float, side: int) -> None:
    def size(book: float) -> float:
        start = initialize({**DEFAULTS, **QUIET, "hedge": 0.0, "depth": book})
        return abs(quiet_step(start, active_usd_m=side * usd_m)[1])

    thin, deep = size(depth), size(depth * factor)
    assert deep <= thin


@given(snapshots(), schedules)
def test_later_inputs_never_reach_back(start: Snapshot, schedule: list[DayInputs]) -> None:
    changed = [*schedule[:-1], replace(schedule[-1], etf_usd_m=schedule[-1].etf_usd_m + 100)]
    a, b = run(start, schedule), run(start, changed)
    assert a.steps[:-1] == b.steps[:-1]


@given(snapshots())
def test_no_days_is_the_start(start: Snapshot) -> None:
    assert run(start, []) == Trajectory(start, ())
    assert run(start, []).end is start
