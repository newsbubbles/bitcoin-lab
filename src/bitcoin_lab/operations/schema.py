"""Check arguments against an operation's published schema."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, NoReturn

from bitcoin_lab.compat.text import dumps, number_text
from bitcoin_lab.domain.errors import LabError


def _refuse(field: str, message: str, expected: str) -> NoReturn:
    raise LabError(
        "VALIDATION_ERROR",
        field,
        message,
        f"Correct {field} using the declared input schema. Expected {expected}. "
        "Call describe_model for parameter units and bounds.",
        {"expected": expected},
    )


def _number(value: Any, schema: Mapping[str, Any], path: str) -> None:
    if (
        not isinstance(value, float)
        or not math.isfinite(value)
        or (schema["type"] == "integer" and not value.is_integer())
    ):
        _refuse(path, "Numeric type mismatch", schema["type"])
    low, high = schema.get("minimum"), schema.get("maximum")
    if (low is not None and value < low) or (high is not None and value > high):
        first = "-infinity" if low is None else number_text(low)
        last = "infinity" if high is None else number_text(high)
        _refuse(path, "Number is outside declared bounds", f"{first} to {last}")


def _array(value: Any, schema: Mapping[str, Any], path: str) -> None:
    if not isinstance(value, list):
        _refuse(path, "Type mismatch", "array")
    low, high = schema.get("minItems"), schema.get("maxItems")
    if (low is not None and len(value) < low) or (high is not None and len(value) > high):
        _refuse(path, "Wrong number of items", f"{low or 0} to {'unlimited' if high is None else high}")
    if schema.get("uniqueItems") and len({dumps(v) for v in value}) != len(value):
        _refuse(path, "Duplicate array values", "unique values")
    if "items" in schema:
        for i, item in enumerate(value):
            check(item, schema["items"], f"{path}[{i}]")


def _object(value: Any, schema: Mapping[str, Any], path: str) -> None:
    if not isinstance(value, dict):
        _refuse(path, "Type mismatch", "object")
    for name in schema.get("required", ()):
        if name not in value:
            _refuse(f"{path}.{name}", "Required parameter is missing", "declared field")
    properties, others = schema.get("properties", {}), schema.get("additionalProperties")
    for name, item in value.items():
        if name in properties:
            check(item, properties[name], f"{path}.{name}")
        elif others is False:
            _refuse(f"{path}.{name}", "Unknown parameter", "one of " + ", ".join(properties))
        elif isinstance(others, Mapping):
            check(item, others, f"{path}.{name}")


def check(value: Any, schema: Mapping[str, Any], path: str = "$") -> None:
    """Refuse the first problem found. ``value`` must come from ``normalize``: numbers are floats.

    A part of the schema without a type, such as a relationship reference, is checked by its operation.
    """
    choices: Sequence[str] | None = schema.get("enum")
    if choices and (not isinstance(value, str) or value not in choices):
        _refuse(path, "Value is not one of the allowed choices", ", ".join(choices))
    kind = schema.get("type")
    if kind in ("number", "integer"):
        _number(value, schema, path)
    elif kind == "string" and not isinstance(value, str):
        _refuse(path, "Type mismatch", "string")
    elif kind == "boolean" and not isinstance(value, bool):
        _refuse(path, "Type mismatch", "boolean")
    elif kind == "array":
        _array(value, schema, path)
    elif kind == "object":
        _object(value, schema, path)
