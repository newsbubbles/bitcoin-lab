"""Declare a forecast before the outcome, then score it unchanged. The caller keeps the record."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from bitcoin_lab.compat.text import legacy_fingerprint
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import MODEL_VERSION
from bitcoin_lab.research.quotes import read_quote, read_time


def declare_forecast(x: Mapping[str, Any]) -> dict[str, Any]:
    made, target = read_time(x["made_at"], "made_at"), read_time(x["target_at"], "target_at")
    quote = read_quote(x["reference_quote"])
    if target <= made or read_time(quote["as_of"], "reference_quote.as_of") > made:
        raise LabError(
            "TIME_ORDER",
            "target_at",
            "Forecast target must be later than declaration, and reference data must precede declaration.",
            "Choose a future target and a quote already observed at declaration.",
        )
    forecast = {
        "made_at": x["made_at"],
        "target_at": x["target_at"],
        "threshold_usd": x["threshold_usd"],
        "operator": x["operator"],
        "probability": x["probability"],
        "baseline_probability": x.get("baseline_probability", 0.5),
        "reference_quote": quote,
        "hypothesis": x.get("hypothesis", ""),
        "max_lateness_seconds": x.get("max_lateness_seconds", 3600.0),
    }
    return {
        "version": MODEL_VERSION,
        "forecast_id": legacy_fingerprint(forecast),
        "forecast": forecast,
        "note": "Save this receipt in the agent harness now. The caller-declared timestamp alone does not "
        "prove prospective timing; use the server audit receipt or append-only harness log. No live order.",
    }


def score_forecast(x: Mapping[str, Any]) -> dict[str, Any]:
    declaration = x["declaration"]
    forecast, quote = declaration["forecast"], read_quote(x["outcome_quote"])
    if legacy_fingerprint(forecast) != declaration["forecast_id"]:
        raise LabError(
            "FORECAST_CHANGED",
            "declaration.forecast_id",
            "Declaration fingerprint does not match payload.",
            "Retrieve the unchanged previously saved forecast; "
            "do not regenerate it after observing the outcome.",
        )
    seen = read_time(quote["as_of"], "outcome_quote.as_of")
    target = read_time(forecast["target_at"], "target_at")
    if seen < target or seen > target + forecast.get("max_lateness_seconds", math.inf) * 1000:
        raise LabError(
            "OUTCOME_WINDOW",
            "outcome_quote.as_of",
            "Outcome quote is outside the predeclared evaluation window.",
            "Wait for the target time or retrieve a quote inside the declared target window. "
            "Keep the original forecast unchanged.",
        )
    price, threshold = quote["value"], forecast["threshold_usd"]
    event = price >= threshold if forecast["operator"] == "gte" else price <= threshold
    actual = 1 if event else 0
    miss = forecast["probability"] - actual
    baseline_miss = forecast.get("baseline_probability", math.nan) - actual
    return {
        "version": MODEL_VERSION,
        "forecast_id": declaration["forecast_id"],
        "event": event,
        "actual": actual,
        "outcome_quote": quote,
        "brier": miss * miss,
        "baseline_brier": baseline_miss * baseline_miss,
        "probability": forecast["probability"],
        "note": "Single observation, not evidence of edge. Aggregate many prospectively logged forecasts "
        "and compare with a predeclared baseline.",
    }
