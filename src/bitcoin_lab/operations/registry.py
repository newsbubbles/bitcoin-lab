"""The 18 public operations. Every adapter goes through ``execute_operation``."""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from bitcoin_lab import data
from bitcoin_lab.compat.text import display, normalize, to_wire
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import MODEL_DESCRIPTION
from bitcoin_lab.operations.schema import check
from bitcoin_lab.relationships.compose import compose_relationships
from bitcoin_lab.relationships.contract import CATALOG
from bitcoin_lab.relationships.evaluate import evaluate_relationship
from bitcoin_lab.relationships.fitting import benchmark_relationship, fit_relationship
from bitcoin_lab.relationships.inverse import solve_relationship
from bitcoin_lab.research.experiments import (
    benchmark_hypothesis,
    compare_scenarios,
    run_ensemble,
    run_scenario,
    sweep_parameter,
)
from bitcoin_lab.research.forecasts import declare_forecast, score_forecast
from bitcoin_lab.research.paper import advance_paper_account, open_paper_account
from bitcoin_lab.research.selfcheck import check_invariants
from bitcoin_lab.research.signals import benchmark_signal

Handler = Callable[[Mapping[str, Any]], Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class Operation:
    name: str
    description: str
    schema: Mapping[str, Any]
    handler: Handler


def _describe_model(_: Mapping[str, Any]) -> Mapping[str, Any]:
    return {**MODEL_DESCRIPTION, "operation_catalog": _PUBLISHED}


def _list_relationships(_: Mapping[str, Any]) -> Mapping[str, Any]:
    return CATALOG


_HANDLERS: Mapping[str, Handler] = {
    "list_relationships": _list_relationships,
    "evaluate_relationship": evaluate_relationship,
    "solve_relationship": solve_relationship,
    "compose_relationships": compose_relationships,
    "fit_relationship": fit_relationship,
    "benchmark_relationship": benchmark_relationship,
    "describe_model": _describe_model,
    "run_scenario": run_scenario,
    "run_ensemble": run_ensemble,
    "compare_scenarios": compare_scenarios,
    "sweep_parameter": sweep_parameter,
    "benchmark_hypothesis": benchmark_hypothesis,
    "benchmark_signal": benchmark_signal,
    "declare_forecast": declare_forecast,
    "score_forecast": score_forecast,
    "open_paper_account": open_paper_account,
    "advance_paper_account": advance_paper_account,
    "check_invariants": check_invariants,
}
_PUBLISHED: list[dict[str, Any]] = data.load("operations.json")

OPERATIONS: Mapping[str, Operation] = MappingProxyType(
    {
        o["name"]: Operation(o["name"], o["description"], o["inputSchema"], _HANDLERS[o["name"]])
        for o in _PUBLISHED
    }
)
_NO_ARGUMENTS: Mapping[str, Any] = MappingProxyType({})


def list_operations() -> list[dict[str, Any]]:
    """Names, descriptions and input schemas, in the original's order."""
    return copy.deepcopy(_PUBLISHED)


def execute_operation(name: object, arguments: object = _NO_ARGUMENTS) -> dict[str, Any]:
    """Run one operation on plain JSON values. Raises ``LabError`` when it refuses.

    The arguments are copied first, so the caller's data never changes. The result is new plain JSON.
    """
    operation = OPERATIONS.get(name) if isinstance(name, str) else None
    if operation is None:
        raise LabError(
            "UNKNOWN_OPERATION",
            normalize(name),
            f"Unknown operation {display(normalize(name))}",
            "Use listOperations or MCP tools/list to discover supported operations.",
        )
    try:
        values = normalize(arguments)
    except (TypeError, RecursionError) as error:
        raise LabError(
            "VALIDATION_ERROR",
            "$",
            f"Arguments are not plain JSON: {error}",
            "Send objects with text keys, arrays, numbers, text, booleans and null only.",
        ) from error
    check(values, operation.schema)
    result: dict[str, Any] = to_wire(operation.handler(values))
    return result
