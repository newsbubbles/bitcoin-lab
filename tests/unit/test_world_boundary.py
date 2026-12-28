"""An outside world can only hand over whole, possible states and sane requests.

The first cases are the ones the independent review of 28 December 2026 found accepted.
"""

import copy
import json
import math
import pickle
import random
from collections.abc import Callable
from dataclasses import fields, replace
from typing import Any

import pytest

from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import DEFAULTS, PARAMETERS
from bitcoin_lab.domain.state import MAX_DAY_BTC, MAX_DAY_USD_M, DayInputs, Snapshot
from bitcoin_lab.engine.scenario import initialize, schedule, simulate
from bitcoin_lab.engine.step import run, step
from bitcoin_lab.receipts import step_receipt

SAVED = simulate(DEFAULTS, 40).end.to_dict()


def change(path: str, new: Callable[[float], float]) -> dict[str, Any]:
    saved = copy.deepcopy(SAVED)
    *outer, last = path.split(".")
    holder = saved
    for key in outer:
        holder = holder[key]
    holder[last] = new(holder[last])
    return saved


@pytest.mark.parametrize(
    ("path", "new", "code"),
    [
        ("state.holdings_btc.dealer", lambda v: v + 1_000_000, "INCONSISTENT_STATE"),
        ("state.supply_btc", lambda v: v - 100_000, "INCONSISTENT_STATE"),
        ("state.realized_cap_usd", lambda _: 0, "INCONSISTENT_STATE"),
        ("state.cost_basis_usd.sticky", lambda _: -1e9, "INVALID_STATE"),
        ("state.cost_basis_usd.sticky", lambda v: v * 1.001, "INCONSISTENT_STATE"),
        ("state.holdings_btc.miner", lambda v: v + 0.001, "INCONSISTENT_STATE"),
        ("state.depth_usd_m", lambda _: 1e9, "INVALID_STATE"),
        ("state.price_usd", lambda _: 1.0, "INVALID_STATE"),
        ("state.last_return", lambda _: 5.0, "INVALID_STATE"),
        ("mechanism.leverage", lambda _: 1e6, "INVALID_STATE"),
        ("mechanism.reference_depth_usd_m", lambda _: -550.0, "INVALID_STATE"),
    ],
)
def test_an_impossible_snapshot_is_refused(path: str, new: Callable[[float], float], code: str) -> None:
    Snapshot.from_dict(copy.deepcopy(SAVED))
    with pytest.raises(LabError) as refused:
        Snapshot.from_dict(change(path, new))
    assert refused.value.code == code


def test_coins_moved_between_owners_without_a_price_are_refused() -> None:
    """The coin total still balances here. Only the realized cap shows the change."""
    saved = copy.deepcopy(SAVED)
    holdings, basis = saved["state"]["holdings_btc"], saved["state"]["cost_basis_usd"]
    assert basis["sticky"] != basis["inst"]
    holdings["sticky"] -= 50_000
    holdings["inst"] += 50_000
    with pytest.raises(LabError) as refused:
        Snapshot.from_dict(saved)
    assert refused.value.field == "state.realized_cap_usd"


AMOUNTS = [f.name for f in fields(DayInputs) if f.name != "day"]


@pytest.mark.parametrize("name", AMOUNTS)
def test_an_absurd_request_is_refused(name: str) -> None:
    most = MAX_DAY_BTC if name.endswith("_btc") else MAX_DAY_USD_M
    DayInputs(1, **{name: most})
    for amount in (1e308, math.nextafter(most, math.inf), math.inf, math.nan, -1e308, True, "5", None):
        with pytest.raises(LabError):
            DayInputs(1, **{name: amount})  # type: ignore[arg-type]


def test_the_largest_allowed_requests_give_finite_results() -> None:
    pick = random.Random(7)
    for trial in range(60):
        thin = trial % 2 == 0
        start = initialize({**DEFAULTS, "depth": 25.0 if thin else 5000.0, "price0": 10000.0})
        for day in range(1, 41):
            amounts = {
                n: pick.choice([0.0, 1.0] if n in ("issuance_btc", "rotation_btc") else [-1.0, 0.0, 1.0])
                * (MAX_DAY_BTC if n.endswith("_btc") else MAX_DAY_USD_M)
                for n in AMOUNTS
            }
            result = step(start, DayInputs(day, **amounts))
            json.dumps([step_receipt(start, result), result.snapshot.to_dict()], allow_nan=False)
            assert Snapshot.from_dict(json.loads(json.dumps(result.snapshot.to_dict()))) == result.snapshot
            start = result.snapshot


def test_a_receipt_cannot_hold_a_result_that_is_not_finite() -> None:
    receipt = step(initialize(DEFAULTS), DayInputs(1)).receipt
    for name in ("net_spot_usd_m", "clipped_usd_m", "execution_price_usd", "otc_btc"):
        with pytest.raises(LabError) as refused:
            replace(receipt, **{name: math.nan})
        assert refused.value.code == "NON_FINITE_RESULT"
        assert refused.value.field == f"receipt.{name}"


WITHOUT_DEPTH = {k: v for k, v in DEFAULTS.items() if k != "depth"}


@pytest.mark.parametrize(
    ("parameters", "field"),
    [
        ({**DEFAULTS, "price0": True}, "parameters.price0"),
        ({**DEFAULTS, "price0": "12345"}, "parameters.price0"),
        ({**DEFAULTS, "seed": 3.7}, "parameters.seed"),
        ({**DEFAULTS, "depth": 1_000_000}, "parameters.depth"),
        ({**DEFAULTS, "feedback": -1e20}, "parameters.feedback"),
        ({**DEFAULTS, "etf": math.nan}, "parameters.etf"),
        ({**DEFAULTS, "etf": None}, "parameters.etf"),
        (WITHOUT_DEPTH, "parameters"),
        ({**DEFAULTS, "nonsense": 1}, "parameters"),
        ([1, 2], "parameters"),
    ],
)
def test_every_direct_entry_checks_its_parameters(parameters: Any, field: str) -> None:
    entries: list[Callable[[Any], object]] = [initialize, simulate, lambda p: schedule(p, 5)]
    for entry in entries:
        with pytest.raises(LabError) as refused:
            entry(parameters)
        assert (refused.value.code, refused.value.field) == ("INVALID_PARAMETERS", field)


@pytest.mark.parametrize("name", PARAMETERS)
def test_bounds_are_the_declared_ones(name: str) -> None:
    spec = PARAMETERS[name]
    for inside in (spec.minimum, spec.maximum):
        initialize({**DEFAULTS, name: inside})
    for outside in (spec.minimum - 1, spec.maximum + 1):
        with pytest.raises(LabError):
            initialize({**DEFAULTS, name: outside})


@pytest.mark.parametrize("days", [-1, 2.5, True, "3"])
def test_a_bad_duration_is_refused(days: Any) -> None:
    with pytest.raises(LabError):
        simulate(DEFAULTS, days=days)


def test_a_run_can_stop_anywhere_and_continue() -> None:
    whole = simulate(DEFAULTS, 30)
    first = run(initialize(DEFAULTS), schedule(DEFAULTS, 12))
    assert run(first.end, schedule(DEFAULTS, 18, first_day=13)).end == whole.end


def test_an_error_survives_a_process_boundary() -> None:
    error = LabError("CODE", "field", "message", "hint", {"a": 1})
    assert pickle.loads(pickle.dumps(error)).to_dict() == error.to_dict()  # noqa: S301
