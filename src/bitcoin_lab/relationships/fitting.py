"""Fit coefficients on training rows and score frozen ones on rows held out."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from bitcoin_lab.compat.arithmetic import total
from bitcoin_lab.compat.text import utf16_key, utf16_length
from bitcoin_lab.compat.timestamps import parse_ms, to_iso
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.relationships.contract import Relationship, as_finite, as_object, refuse, resolve
from bitcoin_lab.relationships.evaluate import check_source, evaluate, read_datum, read_parameters

MAX_COMBINATIONS = 256


def _check_rows(rows: Sequence[Any], field: str, relationship: Relationship) -> dict[str, int]:
    """Check labelled rows and return each row's id and time in milliseconds."""
    times: dict[str, int] = {}
    for i, row in enumerate(rows):
        where = f"{field}[{i}]"
        name = row["id"]
        if not name or utf16_length(name) > 200 or name in times:
            refuse(
                where + ".id",
                "Missing or duplicate row id",
                "Use unique stable row ids; keep splits disjoint.",
            )
        time = parse_ms(row["as_of"])
        if time is None:
            refuse(where + ".as_of", "Invalid observation date", "Use a dated ISO observation timestamp.")
        times[name] = time
        read_datum(row["target"], relationship.output, where + ".target")
        check_source(row, where)
        if relationship.output_name in row["values"]:
            refuse(
                where + ".values",
                "Held-out target leaked into model inputs",
                "Remove target from known values.",
            )
    return times


def _error_statistics(errors: Sequence[float]) -> dict[str, float]:
    n = len(errors)
    return {
        "n": n,
        "mae": total(abs(e) for e in errors) / n,
        "rmse": math.sqrt(total(e * e for e in errors) / n),
        "bias": total(errors) / n,
    }


def _combinations(relationship: Relationship, grid: Mapping[str, Any]) -> list[dict[str, float]]:
    combinations: list[dict[str, float]] = [{}]
    for name in sorted(grid, key=utf16_key):
        variable, offered = relationship.parameters.get(name), grid[name]
        if variable is None:
            refuse(
                "parameter_grid." + name,
                "Unknown coefficient or invalid grid",
                "Provide 1–25 values for each declared coefficient.",
            )
        for value in offered:
            if not variable.contains(as_finite(value, name)):
                refuse(name, "Grid value outside bounds")
        values = sorted(dict.fromkeys(offered))
        combinations = [{**c, name: v} for c in combinations for v in values]
        if len(combinations) > MAX_COMBINATIONS:
            refuse(
                "parameter_grid",
                "Grid larger than 256 combinations",
                "Reduce combinations or explore in sequential experiments.",
            )
    return combinations


def fit_relationship(x: Mapping[str, Any]) -> dict[str, Any]:
    relationship = resolve(x["relationship"])
    if relationship.kind != "hypothesis":
        refuse(
            "relationship",
            "Accounting identities are not fitted",
            "Use a candidate hypothesis, or test identity consistency.",
        )
    rows = x["training_rows"]
    times = _check_rows(rows, "training_rows", relationship)
    grid = as_object(x["parameter_grid"], "parameter_grid")
    if not grid:
        refuse("parameter_grid", "No coefficients to fit")
    combinations = _combinations(relationship, grid)
    best: tuple[dict[str, float], dict[str, float]] | None = None
    invalid = 0
    for trial in combinations:
        try:
            parameters = read_parameters(relationship, trial)
            errors = [
                evaluate(relationship, r["values"], parameters)["value"] - r["target"]["value"] for r in rows
            ]
        except LabError:
            invalid += 1
            continue
        metrics = _error_statistics(errors)
        if best is None or metrics["mae"] < best[1]["mae"]:
            best = parameters, metrics
    if best is None:
        refuse(
            "parameter_grid",
            "No valid candidate in grid",
            "Check parameter requirements and mathematical domain.",
        )
    return {
        "relationship": relationship.public,
        "parameters": best[0],
        "training_metrics": best[1],
        "training_ids": list(times),
        "training_end": to_iso(max(times.values())),
        "candidate_count": len(combinations),
        "invalid_candidates": invalid,
        "tie_break": "Sorted deterministic parameter grid; first minimum MAE wins.",
        "status": "fitted_training_only",
        "hint": "Freeze coefficients and test on separately sourced, disjoint holdout data with "
        "benchmark_relationship. Do not optimize against those rows.",
    }


def _check_split(x: Mapping[str, Any], times: Mapping[str, int]) -> None:
    if any(name in times for name in x.get("training_ids", [])):
        refuse(
            "training_ids",
            "Training and holdout overlap",
            "Use disjoint evaluation rows. Fit only on training data.",
            "DATA_LEAKAGE",
        )
    if "training_end" in x:
        end = parse_ms(x["training_end"])
        if end is None or any(t <= end for t in times.values()):
            refuse(
                "training_end",
                "Holdout dates are not strictly after training end",
                "Use a later holdout split or omit temporal benchmark only for explicit "
                "contemporaneous masks.",
                "DATA_LEAKAGE",
            )


def benchmark_relationship(x: Mapping[str, Any]) -> dict[str, Any]:
    relationship = resolve(x["relationship"])
    rows, baseline = x["rows"], x["baseline"]
    times = _check_rows(rows, "rows", relationship)
    parameters = read_parameters(relationship, x.get("parameters"))
    constant = baseline["kind"] == "constant"
    if constant and not relationship.output.contains(as_finite(baseline.get("value"), "baseline.value")):
        refuse("baseline.value", "Baseline outside output domain")
    _check_split(x, times)
    scored = []
    for row in rows:
        predicted = evaluate(relationship, row["values"], parameters)["value"]
        actual = row["target"]["value"]
        reference = (
            baseline["value"]
            if constant
            else read_datum(row.get("baseline"), relationship.output, "row.baseline")
        )
        scored.append(
            {
                "id": row["id"],
                "as_of": row["as_of"],
                "predicted": predicted,
                "actual": actual,
                "baseline": reference,
                "error": predicted - actual,
                "baseline_error": reference - actual,
                "source_url": row.get("source_url"),
            }
        )
    model = _error_statistics([r["error"] for r in scored])
    base = _error_statistics([r["baseline_error"] for r in scored])
    return {
        "relationship_id": relationship.id,
        "version": relationship.version,
        "parameters": parameters,
        "metric_unit": relationship.output.unit,
        "model": model,
        "baseline": base,
        "mae_skill": None if base["mae"] == 0 else 1 - model["mae"] / base["mae"],
        "rows": scored,
        "split": {
            "training_ids": x.get("training_ids", []),
            "training_end": x.get("training_end"),
            "evaluation_rows": len(rows),
        },
        "status": "evaluated_not_promoted",
        "limitations": "Result applies only to the supplied data and baseline. "
        "Provenance is caller-provided; no independent truth check. "
        "Same-day masked estimation is not forecasting.",
    }
