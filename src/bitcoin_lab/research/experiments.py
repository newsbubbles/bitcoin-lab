"""Runs, ensembles, paired comparisons, sweeps and robustness tests."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from bitcoin_lab.compat.rng import DrawStream
from bitcoin_lab.domain.parameters import PARAMETERS
from bitcoin_lab.engine.scenario import simulate
from bitcoin_lab.research.scenario import (
    HEADER,
    METRICS,
    bounded,
    check_parameter,
    day_report,
    outcome,
    read_metric,
    read_scenario,
    read_seeds,
    refuse,
    statistics,
    summarize,
)

ROUNDED_NUISANCES = frozenset({"issuance", "rotation", "deposit"})
MAX_NUISANCES = 15
MAX_COUNTEREXAMPLES = 5


def run_scenario(x: Mapping[str, Any]) -> dict[str, Any]:
    scenario = read_scenario(x.get("scenario", {}))
    path = simulate(scenario.parameters)
    first = day_report(path.start, None)
    reports = [first] + [day_report(r.snapshot, r.receipt) for r in path.steps]
    result: dict[str, Any] = {
        "seed": scenario.parameters["seed"],
        "summary": summarize(path),
        "initial": first,
        "final": reports[-1],
    }
    if x.get("include_path", True):
        result["path"] = reports
    return {**HEADER, "scenario": scenario.public(), "result": result}


def run_ensemble(x: Mapping[str, Any]) -> dict[str, Any]:
    scenario, seeds = read_scenario(x.get("scenario", {})), read_seeds(x)
    runs = []
    for seed in seeds:
        path = simulate({**scenario.parameters, "seed": seed})
        run: dict[str, Any] = {"seed": seed, "summary": summarize(path)}
        if x.get("include_final", False):
            run["final"] = day_report(path.end, path.steps[-1].receipt if path.steps else None)
        runs.append(run)
    return {
        **HEADER,
        "scenario": scenario.public(),
        "seeds": seeds,
        "distribution": {m: statistics([r["summary"][m] for r in runs]) for m in METRICS},
        "runs": runs,
    }


def compare_scenarios(x: Mapping[str, Any]) -> dict[str, Any]:
    a, b = read_scenario(x["a"]), read_scenario(x["b"])
    seeds, metric = read_seeds(x), read_metric(x)
    if a.parameters["days"] != b.parameters["days"]:
        refuse("paired scenarios need the same days")
    rows = []
    for seed in seeds:
        left, right = outcome(a.parameters, seed, metric), outcome(b.parameters, seed, metric)
        rows.append({"seed": seed, "a": left, "b": right, "delta_b_minus_a": right - left})
    return {
        **HEADER,
        "metric": metric,
        "scenario_a": a.public(),
        "scenario_b": b.public(),
        "seeds": seeds,
        "distribution_delta": statistics([r["delta_b_minus_a"] for r in rows]),
        "paired_runs": rows,
    }


def sweep_parameter(x: Mapping[str, Any]) -> dict[str, Any]:
    scenario, name = read_scenario(x.get("scenario", {})), x["parameter"]
    if name not in PARAMETERS or name in ("seed", "days"):
        refuse("sweep needs a valid non-seed, non-duration parameter")
    for value in x["values"]:
        check_parameter(name, value)
    seeds, metric = read_seeds(x), read_metric(x)
    base = [outcome(scenario.parameters, seed, metric) for seed in seeds]
    points = []
    for value in x["values"]:
        changed = {**scenario.parameters, name: value}
        results = [outcome(changed, seed, metric) for seed in seeds]
        points.append(
            {
                "value": value,
                "outcome": statistics(results),
                "paired_delta_vs_original": statistics([r - b for r, b in zip(results, base, strict=True)]),
            }
        )
    return {
        **HEADER,
        "base": scenario.public(),
        "swept_parameter": name,
        "metric": metric,
        "seeds": seeds,
        "points": points,
        "note": "Swept values are intervention assumptions, not verified estimates.",
    }


def check_nuisance(ranges: Mapping[str, Any]) -> Mapping[str, Any]:
    if len(ranges) > MAX_NUISANCES:
        refuse("max 15 nuisance parameters")
    for name, (low, high) in ranges.items():
        if low > high:
            refuse("invalid nuisance range for " + name)
    return ranges


def draw_nuisance(ranges: Mapping[str, Any], draw: DrawStream) -> dict[str, float]:
    """One uniform draw per parameter, in the caller's order. The order decides who gets which draw."""
    sampled = {}
    for name, (low, high) in ranges.items():
        value = low + (high - low) * draw()
        if name in ROUNDED_NUISANCES:
            floor = math.floor(value)
            value = float(floor + 1 if value - floor >= 0.5 else floor)
        sampled[name] = value
    return sampled


def draw_seed(draw: DrawStream) -> int:
    return 1 + math.floor(draw() * 999)


def _holds(direction: str, delta: float, tolerance: float) -> bool:
    if direction == "increase":
        return delta > tolerance
    if direction == "decrease":
        return delta < -tolerance
    return abs(delta) <= tolerance


def benchmark_hypothesis(x: Mapping[str, Any]) -> dict[str, Any]:
    scenario, intervention = read_scenario(x.get("base", {})), x["intervention"]
    ranges, metric = check_nuisance(x.get("nuisance", {})), read_metric(x)
    for name in intervention:
        if name in ranges:
            refuse("parameter cannot be both nuisance and intervention: " + name)
    if not intervention:
        refuse("at least one intervention required")
    direction = x.get("direction", "increase")
    tolerance = bounded(x.get("tolerance", 1e-6), 0, 1e12, "tolerance")
    trials, seed = int(x.get("trials", 30)), int(x.get("seed", 42))
    draw = DrawStream(seed)
    rows: list[dict[str, Any]] = []
    for trial in range(1, trials + 1):
        sampled = draw_nuisance(ranges, draw)
        market_seed = draw_seed(draw)
        reference = {**scenario.parameters, **sampled}
        a = outcome(reference, market_seed, metric)
        b = outcome({**reference, **intervention}, market_seed, metric)
        rows.append(
            {
                "trial": trial,
                "seed": market_seed,
                "nuisance": sampled,
                "a": a,
                "b": b,
                "delta": b - a,
                "pass": _holds(direction, b - a, tolerance),
            }
        )
    passed = sum(1 for r in rows if r["pass"])
    return {
        **HEADER,
        "metric": metric,
        "direction": direction,
        "tolerance": tolerance,
        "base": scenario.public(),
        "intervention": intervention,
        "nuisance": ranges,
        "sampling": "Independent uniform nuisance ranges; common market-noise seed within each pair",
        "experiment_seed": seed,
        "trials": trials,
        "passed": passed,
        "pass_fraction": passed / trials,
        "delta_distribution": statistics([r["delta"] for r in rows]),
        # The first failures, not the worst ones. Audit B-5.
        "worst_counterexamples": [r for r in rows if not r["pass"]][:MAX_COUNTEREXAMPLES],
        "rows": rows,
        "interpretation": "Pass fraction describes the chosen synthetic distribution only. "
        "Counterexamples identify sensitivity and failed assumptions, not market odds.",
    }
