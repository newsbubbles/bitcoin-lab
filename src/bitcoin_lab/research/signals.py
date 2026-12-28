"""Score a rule declared in advance against a base rate, using only what an observer could see."""

from __future__ import annotations

import operator
from collections.abc import Callable, Mapping
from typing import Any

from bitcoin_lab.compat.arithmetic import total
from bitcoin_lab.compat.rng import DrawStream
from bitcoin_lab.engine.scenario import simulate
from bitcoin_lab.engine.step import StepResult
from bitcoin_lab.research.experiments import check_nuisance, draw_nuisance, draw_seed
from bitcoin_lab.research.scenario import HEADER, bounded, market_value_ratio, read_scenario

FEATURES: Mapping[str, Callable[[StepResult], float]] = {
    "net_spot_pressure_usd_m": lambda r: r.receipt.net_spot_usd_m,
    "depth_usd_m": lambda r: r.snapshot.state.depth_usd_m,
    "open_interest_usd_m": lambda r: r.snapshot.state.open_interest_usd_m,
    "mvrv": lambda r: market_value_ratio(
        r.snapshot.state.price_usd, r.snapshot.state.realized_cap_usd, r.snapshot.state.supply_btc
    ),
    "last_return_pct": lambda r: r.snapshot.state.last_return * 100,
    "realized_cap_change_usd_m": lambda r: r.receipt.realized_cap_change_usd / 1e6,
    "forced_exit_usd_m": lambda r: r.receipt.forced_exit_usd_m,
}
OPERATORS: Mapping[str, Callable[[float, float], bool]] = {
    "lt": operator.lt,
    "gt": operator.gt,
    "lte": operator.le,
    "gte": operator.ge,
}
DEFAULT_NUISANCE: Mapping[str, list[float]] = {
    "retail": [-300.0, 150.0],
    "etf": [-200.0, 200.0],
    "depth": [120.0, 1400.0],
    "lev": [3.0, 25.0],
    "liquidity": [50.0, 150.0],
    "shock": [-50.0, 50.0],
}
CALIBRATION_OFFSET = 10000
TEST_OFFSET = 20000
"""Fixed distances between seeds. The two splits are therefore not independent. Audit B-3."""


def benchmark_signal(x: Mapping[str, Any]) -> dict[str, Any]:
    scenario = read_scenario(x.get("scenario", {}))
    ranges = check_nuisance(x.get("nuisance", DEFAULT_NUISANCE))
    rule = x["rule"]
    threshold = bounded(rule["threshold"], -1e12, 1e12, "rule threshold")
    observed_on, horizon = int(x.get("observation_day", 5)), int(x.get("horizon_days", 10))
    drawdown = bounded(x.get("drawdown_pct", 10.0), 0.1, 99, "drawdown_pct")
    trials, seed = int(x.get("trials_per_split", 50)), int(x.get("seed", 131))
    feature, compare = FEATURES[rule["feature"]], OPERATORS[rule["operator"]]

    def split(offset: int) -> list[dict[str, Any]]:
        draw = DrawStream(seed + offset)
        rows = []
        for _ in range(trials):
            sampled = draw_nuisance(ranges, draw)
            parameters = {**scenario.parameters, **sampled, "seed": draw_seed(draw)}
            steps = simulate(parameters, observed_on + horizon).steps
            seen = steps[observed_on - 1]
            price = seen.snapshot.state.price_usd
            value = feature(seen)
            match = compare(value, threshold)
            event = any(
                100 * (1 - later.snapshot.state.price_usd / price) >= drawdown
                for later in steps[observed_on:]
            )
            rows.append(
                {
                    "feature": value,
                    "match": match,
                    "probability": rule["p_true"] if match else rule["p_false"],
                    "event": 1 if event else 0,
                }
            )
        return rows

    calibration, test = split(CALIBRATION_OFFSET), split(TEST_OFFSET)
    base_rate = total(r["event"] for r in calibration) / trials

    def brier(misses: list[float]) -> float:
        return total(miss * miss for miss in misses) / trials

    score = brier([r["probability"] - r["event"] for r in test])
    base = brier([base_rate - r["event"] for r in test])
    return {
        **HEADER,
        "scenario": scenario.public(),
        "nuisance": ranges,
        "rule": rule,
        "observation_day": observed_on,
        "horizon_days": horizon,
        "drawdown_pct": drawdown,
        "calibration_event_rate": base_rate,
        "test_event_rate": total(r["event"] for r in test) / trials,
        "rule_brier": score,
        "base_rate_brier": base,
        "brier_skill": None if base == 0 else 1 - score / base,
        "test": test,
        "interpretation": "Lower Brier is better. A positive test skill score beats a calibration-split "
        "constant base rate under this simulator only. Repeatedly tuning rules on the test split invalidates "
        "its holdout status. No live trading or proof of real-world edge.",
    }
