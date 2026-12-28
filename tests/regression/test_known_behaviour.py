"""The audit's findings, pinned. The port keeps them on purpose.

If one of these fails, the port's results changed. That needs the owner's approval, not a new test.
"""

from typing import Any

import pytest

from bitcoin_lab.compat.rng import DrawStream
from bitcoin_lab.compat.text import legacy_fingerprint
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import DEFAULTS
from bitcoin_lab.engine.scenario import simulate
from bitcoin_lab.operations import execute_operation

SELL_OFF = {"retail": -600.0, "depth": 25.0, "lev": 30.0, "noise": 0.0, "miner": 0.0, "feedback": 0.0}


@pytest.mark.parametrize(("hedge", "rises"), [(0.0, True), (20.0, False)])
def test_b1_forced_exits_without_a_hedge_move_vulnerability_the_wrong_way(hedge: float, rises: bool) -> None:
    path = simulate({**DEFAULTS, **SELL_OFF, "hedge": hedge}, 1)
    assert path.steps[0].receipt.forced_exit_usd_m > 0
    change = path.end.state.vulnerable_long_share - path.start.state.vulnerable_long_share
    assert (change > 0) == rises


def test_b2_leakage_continues_when_no_coins_can_move() -> None:
    drained = {"otc": -600.0, "leak": 100.0, "price0": 10000.0, "rc0": 10000.0, "noise": 0.0, "miner": 0.0}
    receipt = simulate({**DEFAULTS, **drained}, 180).steps[-1].receipt
    leakage = next(f for f in receipt.flows if f.label == "OTC hedge / leakage")
    assert abs(receipt.otc_btc) < 1e-6
    assert leakage.usd_m == -600


def test_b3_the_two_splits_keep_a_constant_distance() -> None:
    distances = set()
    for seed in (1, 131, 500):
        a, b = DrawStream(seed + 10000), DrawStream(seed + 20000)
        distances.add(round((b() - a()) % 1, 6))
    assert distances == {0.875524}


def test_b4_nearby_seeds_start_almost_alike() -> None:
    first = [DrawStream(seed)() for seed in range(42, 52)]
    assert max(first) - min(first) < 0.004


def test_b8_the_legacy_fingerprint_reads_half_of_an_emoji() -> None:
    assert legacy_fingerprint("😀") == legacy_fingerprint("😁") == "26c73dde"


def identity(low: float, high: float) -> dict[str, Any]:
    number = {"unit": "u", "description": "x", "min": low, "max": high}
    return {
        "id": "same",
        "version": "1",
        "kind": "hypothesis",
        "description": "y is x",
        "inputs": {"x": number},
        "output": {**number, "name": "y"},
        "expression": {"var": "x"},
    }


def benchmark(limit: float, value: float, target: float, **labels: str) -> dict[str, Any]:
    row = {
        "id": "held",
        "as_of": "2025-02-01",
        "values": {"x": {"unit": "u", "value": value, **labels}},
        "target": {"unit": "u", "value": target},
        "baseline": {"unit": "u", "value": 0},
    }
    split = {"training_end": "2025-01-01", "training_ids": ["train"]}
    arguments = {"relationship": identity(-limit, limit), "rows": [row], "baseline": {"kind": "row"}, **split}
    return execute_operation("benchmark_relationship", arguments)


def test_b11_a_benchmark_can_finish_with_metrics_it_could_not_calculate() -> None:
    far, opposite = benchmark(1e308, 1e200, 0), benchmark(1e308, 1e308, -1e308)
    assert far["status"] == opposite["status"] == "evaluated_not_promoted"
    assert (far["model"]["mae"], far["model"]["rmse"]) == (1e200, None)
    assert [opposite["model"][m] for m in ("mae", "rmse", "bias")] == [None, None, None]


def test_b12_a_fit_reports_a_wrong_unit_as_a_grid_error() -> None:
    slope = {"unit": "ratio", "description": "k", "min": 0, "max": 10}
    line = {"op": "mul", "args": [{"var": "x"}, {"var": "k"}]}
    row = {
        "id": "a",
        "as_of": "2025-01-01",
        "values": {"x": {"unit": "WRONG", "value": 5}},
        "target": {"unit": "u", "value": 5},
    }
    arguments = {
        "relationship": {**identity(0, 100), "parameters": {"k": slope}, "expression": line},
        "training_rows": [row],
        "parameter_grid": {"k": [1, 2]},
    }
    with pytest.raises(LabError, match="No valid candidate in grid") as caught:
        execute_operation("fit_relationship", arguments)
    assert caught.value.field == "parameter_grid"


def test_m11_a_benchmark_accepts_an_input_dated_after_its_target() -> None:
    result = benchmark(100, 42, 42, as_of="2026-02-01", scope="future")
    assert result["model"]["mae"] == 0
    assert result["mae_skill"] == 1


def test_d3_prototype_names_are_refused() -> None:
    for name in ("constructor", "toString", "__proto__", "hasOwnProperty"):
        with pytest.raises(LabError, match="Unknown operation"):
            execute_operation(name)
        with pytest.raises(LabError, match="Unknown parameter"):
            execute_operation("run_scenario", {"scenario": {"overrides": {name: 5}}})
        with pytest.raises(LabError, match="Unknown parameter"):
            execute_operation("run_scenario", {name: 5})
