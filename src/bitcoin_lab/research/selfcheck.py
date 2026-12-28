"""Checks the running package can make on itself."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from bitcoin_lab.domain.parameters import DEFAULTS, PRESETS
from bitcoin_lab.domain.state import ROUNDING_BTC
from bitcoin_lab.engine.scenario import simulate
from bitcoin_lab.engine.step import Trajectory
from bitcoin_lab.research.scenario import HEADER, refuse

SEEDS = (1, 42, 333, 999)
DAYS = 180
TOLERANCE = 1e-6


def _preset(name: str) -> Trajectory:
    return simulate({**DEFAULTS, **PRESETS[name].values})


def _price_move(path: Trajectory) -> float:
    return path.end.state.price_usd - path.start.state.price_usd


def _institutional_change(path: Trajectory) -> float:
    return path.end.state.holdings_btc.inst - path.start.state.holdings_btc.inst


def stock_conservation() -> dict[str, float]:
    worst = 0.0
    for name, preset in PRESETS.items():
        for seed in SEEDS:
            for result in simulate({**DEFAULTS, **preset.values, "seed": seed}, DAYS).steps:
                worst = max(worst, abs(result.snapshot.state.ledger_error_btc))
                if worst > ROUNDING_BTC:
                    refuse(name + " conservation failure")
    return {"max_absolute_error_btc": worst}


def same_seed_reproducible() -> str:
    parameters = {**DEFAULTS, "seed": 77}
    if simulate(parameters) != simulate(parameters):
        refuse("non-deterministic output")
    return "identical paths"


def otc_without_leakage() -> dict[str, float]:
    path = _preset("otc")
    if abs(_price_move(path)) > TOLERANCE or _institutional_change(path) <= 0:
        refuse("OTC isolation failed")
    return {"price_move": _price_move(path), "btc_change": _institutional_change(path)}


def custody_rotation_no_trade() -> dict[str, float]:
    path = _preset("rotation")
    if abs(_price_move(path)) > TOLERANCE or abs(_institutional_change(path)) > TOLERANCE:
        refuse("custody isolation failed")
    change = path.end.state.exchange_btc - path.start.state.exchange_btc
    return {"price_move": _price_move(path), "exchange_change": change}


def depth_causal_response() -> dict[str, float]:
    sale = {**DEFAULTS, "noise": 0, "miner": 0, "feedback": 0, "retail": -60, "days": 1, "hedge": 0}
    thin = simulate({**sale, "depth": 200}).end.state.price_usd
    deep = simulate({**sale, "depth": 600}).end.state.price_usd
    if thin >= deep:
        refuse("depth check failed")
    return {"thin_book": thin, "deep_book": deep}


CHECKS: tuple[Callable[[], Any], ...] = (
    stock_conservation,
    same_seed_reproducible,
    otc_without_leakage,
    custody_rotation_no_trade,
    depth_causal_response,
)


def check_invariants(_: Mapping[str, Any]) -> dict[str, Any]:
    """Run every check. A failure is reported next to the others, not raised."""
    checks = []
    for check in CHECKS:
        try:
            checks.append({"name": check.__name__, "passed": True, "detail": check()})
        except Exception as error:
            checks.append({"name": check.__name__, "passed": False, "detail": str(error)})
    return {**HEADER, "passed": all(c["passed"] for c in checks), "checks": checks}
