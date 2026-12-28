"""The audit's findings, pinned. The port keeps them on purpose.

If one of these fails, the port's results changed. That needs the owner's approval, not a new test.
"""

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


def test_d3_prototype_names_are_refused() -> None:
    for name in ("constructor", "toString", "__proto__", "hasOwnProperty"):
        with pytest.raises(LabError, match="Unknown operation"):
            execute_operation(name)
        with pytest.raises(LabError, match="Unknown parameter"):
            execute_operation("run_scenario", {"scenario": {"overrides": {name: 5}}})
        with pytest.raises(LabError, match="Unknown parameter"):
            execute_operation("run_scenario", {name: 5})
