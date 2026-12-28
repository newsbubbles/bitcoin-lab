"""Scenarios as the public operations see them: a preset, overrides, evidence and a summary of the run."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple, NoReturn

from bitcoin_lab.compat.arithmetic import total
from bitcoin_lab.compat.text import number_text
from bitcoin_lab.compat.timestamps import parse_ms
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import (
    DEFAULTS,
    INTEGER_PARAMETERS,
    MODEL_DESCRIPTION,
    MODEL_VERSION,
    PARAMETERS,
    PRESETS,
)
from bitcoin_lab.domain.state import Snapshot
from bitcoin_lab.engine.scenario import simulate
from bitcoin_lab.engine.step import StepReceipt, Trajectory

METRICS: tuple[str, ...] = tuple(MODEL_DESCRIPTION["metrics"])
DISCLAIMER: str = MODEL_DESCRIPTION["disclaimer"]
HEADER: Mapping[str, str] = {"version": MODEL_VERSION, "disclaimer": DISCLAIMER}
DEFAULT_SEEDS = tuple(range(42, 52))
_WEB = re.compile(r"https?://")

_HINTS = (
    (
        r"evidence|observation|source_url|classification|as_of|mapping",
        "Use describe_model for exact evidence schema and units; record a dated public source. "
        "If uncertain, mark the input assumption or proxy rather than observed.",
    ),
    (
        r"same days|horizon|duration",
        "Use the same scenario days for comparisons. Keep intervention duration fixed.",
    ),
    (
        r"nuisance|intervention",
        "Choose distinct intervention and nuisance keys; ranges must be ordered within parameter bounds.",
    ),
    (
        r"seed",
        "Supply distinct integers between 1 and 999; reuse those seeds for paired scenarios.",
    ),
    (
        r"unknown|parameter|metric|preset|between|invalid|must",
        "Call describe_model; choose a documented value, key and units, then retry with valid bounds.",
    ),
)
_OTHER_HINT = "Review operation schema and assumptions, change only the invalid input, then retry."


def refuse(message: str) -> NoReturn:
    hint = next((h for pattern, h in _HINTS if re.search(pattern, message, re.IGNORECASE)), _OTHER_HINT)
    raise LabError("INVALID_SCENARIO", None, message, hint)


def bounded(value: float, minimum: float, maximum: float, label: str) -> float:
    if not minimum <= value <= maximum:
        refuse(f"{label} must be between {number_text(minimum)} and {number_text(maximum)}")
    return value


def check_parameter(name: str, value: float) -> None:
    spec = PARAMETERS[name]
    bounded(value, spec.minimum, spec.maximum, name)
    if name in INTEGER_PARAMETERS and value != int(value):
        refuse(name + " must be an integer")


class Scenario(NamedTuple):
    preset: str
    parameters: Mapping[str, float]
    evidence: Mapping[str, Any]

    def public(self) -> dict[str, Any]:
        return {"preset": self.preset, "parameters": self.parameters, "evidence": self.evidence}


def _is_dated_source(record: Mapping[str, Any]) -> bool:
    return bool(_WEB.match(record.get("source_url", ""))) and parse_ms(record.get("as_of", "")) is not None


def _evidence(x: Mapping[str, Any], parameters: Mapping[str, float]) -> dict[str, Any]:
    """Check the caller's evidence. Observations are kept apart: they never set a parameter."""
    records = x.get("parameter_evidence", {})
    for name, record in records.items():
        if abs(record["value"] - parameters[name]) > 1e-8:
            refuse(f"{name} evidence value and unit must match the effective parameter")
        if record["classification"] != "assumption" and not _is_dated_source(record):
            refuse(f"{name} evidence needs source_url and as_of")
        if record["classification"] == "proxy" and not record.get("note"):
            refuse(f"{name} proxy needs a mapping note")
    observations = x.get("observations", [])
    for observation in observations:
        if not _is_dated_source(observation):
            refuse("each observation needs metric, numeric value, unit, source_url and as_of")
    return {
        "parameters": {
            name: records.get(name)
            or {
                "value": value,
                "unit": PARAMETERS[name].unit,
                "classification": "assumption",
                "note": "Model default/preset or scenario override, not verified data",
            }
            for name, value in parameters.items()
        },
        "observations": observations,
        "source_verification": "Caller-supplied provenance. This service validates structure, not the truth "
        "of a source. Observations do not automatically set parameters.",
    }


def read_scenario(x: Mapping[str, Any]) -> Scenario:
    preset = x.get("preset", "neutral")
    parameters = {**DEFAULTS, **PRESETS[preset].values, **x.get("overrides", {})}
    return Scenario(preset, parameters, _evidence(x, parameters))


def read_seeds(x: Mapping[str, Any]) -> list[int]:
    return [int(s) for s in x.get("seeds", DEFAULT_SEEDS)]


def read_metric(x: Mapping[str, Any]) -> str:
    return str(x.get("metric", "price_return_pct"))


def summarize(path: Trajectory) -> dict[str, float]:
    first, last = path.start.state, path.end.state
    peak, drawdown = first.price_usd, 0.0
    for result in path.steps:
        price = result.snapshot.state.price_usd
        peak = max(peak, price)
        drawdown = max(drawdown, 100 * (1 - price / peak))
    exits = [r.receipt.forced_exit_usd_m for r in path.steps]
    errors = [abs(r.snapshot.state.ledger_error_btc) for r in path.steps]
    return {
        "price_return_pct": 100 * (last.price_usd / first.price_usd - 1),
        "max_drawdown_pct": drawdown,
        "realized_cap_change_pct": 100 * (last.realized_cap_usd / first.realized_cap_usd - 1),
        "institutional_btc_change": last.holdings_btc.inst - first.holdings_btc.inst,
        "exchange_custody_change_btc": last.exchange_btc - first.exchange_btc,
        "total_forced_exit_usd_m": total(exits),
        "peak_forced_exit_usd_m": max(exits, default=0),
        "end_depth_usd_m": last.depth_usd_m,
        "end_oi_usd_m": last.open_interest_usd_m,
        "end_price_usd": last.price_usd,
        "end_realized_cap_usd": last.realized_cap_usd,
        "ledger_max_absolute_error_btc": max(errors, default=0),
    }


def market_value_ratio(price: float, realized_cap: float, supply: float) -> float:
    """MVRV. Infinite when nothing has been realized."""
    realized_price = realized_cap / supply
    return price / realized_price if realized_price else math.inf


def day_report(snapshot: Snapshot, receipt: StepReceipt | None) -> dict[str, Any]:
    """One day as the operations show it. Day zero has no receipt."""
    s = snapshot.state
    flows = [{"label": f.label, "value": f.usd_m} for f in receipt.flows] if receipt else []
    if receipt:
        flows.append({"label": "Inventory constraint adjustment", "value": receipt.clipped_usd_m})
    return {
        "day": s.day,
        "price_usd": s.price_usd,
        "realized_cap_usd": s.realized_cap_usd,
        "realized_price_usd": s.realized_cap_usd / s.supply_btc,
        "mvrv": market_value_ratio(s.price_usd, s.realized_cap_usd, s.supply_btc),
        "issued_btc": s.supply_btc,
        "owners_btc": s.holdings_btc._asdict(),
        "exchange_custody_btc": s.exchange_btc,
        "spot_depth_usd_m_per_1pct": s.depth_usd_m,
        "futures_oi_usd_m": s.open_interest_usd_m,
        "forced_exit_usd_m": receipt.forced_exit_usd_m if receipt else 0,
        "net_spot_pressure_usd_m": receipt.net_spot_usd_m if receipt else 0,
        "otc_transfer_btc": receipt.otc_btc if receipt else 0,
        "same_owner_rotation_btc": receipt.rotated_btc if receipt else 0,
        "exchange_deposit_btc": receipt.deposit_btc if receipt else 0,
        "realized_cap_change_usd": receipt.realized_cap_change_usd if receipt else 0,
        "flow_components": flows,
        "ledger_error_btc": s.ledger_error_btc if receipt else 0,
    }


def outcome(parameters: Mapping[str, float], seed: int, metric: str) -> float:
    return summarize(simulate({**parameters, "seed": seed}))[metric]


def statistics(values: Sequence[float]) -> dict[str, float]:
    """Quantiles by linear interpolation, and the population standard deviation."""
    a = sorted(values)
    n = len(a)

    def quantile(fraction: float) -> float:
        i = (n - 1) * fraction
        low, high = math.floor(i), math.ceil(i)
        return a[low] + (a[high] - a[low]) * (i - low)

    mean = total(a) / n
    return {
        "n": n,
        "min": a[0],
        "p10": quantile(0.1),
        "p25": quantile(0.25),
        "median": quantile(0.5),
        "p75": quantile(0.75),
        "p90": quantile(0.9),
        "max": a[-1],
        "mean": mean,
        "stddev": math.sqrt(total((x - mean) * (x - mean) for x in a) / n),
    }
