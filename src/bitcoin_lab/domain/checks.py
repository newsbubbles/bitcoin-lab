"""Strict reading of numbers and objects. Nothing is coerced, defaulted or ignored."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from typing import Any

from bitcoin_lab.domain.errors import LabError

MAX_INTEGER = 2**53
"""Past this, JSON readers can no longer tell neighbouring integers apart."""


def failure(field: str, message: str, code: str = "INVALID_STATE") -> LabError:
    return LabError(code, field, message, "Correct this field. Missing data is never read as zero.")


def finite(
    value: object,
    field: str,
    minimum: float = -math.inf,
    maximum: float = math.inf,
    code: str = "INVALID_STATE",
) -> float:
    """Read a number strictly: no booleans, no text, no NaN, no infinity."""
    if type(value) is float and minimum <= value <= maximum and value - value == 0:
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise failure(field, "Expected a number", code)
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise failure(field, "Expected a finite number", code)
    if not minimum <= number <= maximum:
        raise failure(field, f"Expected a number from {minimum} to {maximum}", code)
    return number


def integer(
    value: object, field: str, minimum: int, maximum: int = MAX_INTEGER, code: str = "INVALID_STATE"
) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise failure(field, f"Expected an integer from {minimum} to {maximum}", code)
    return value


def exact_keys(
    value: object, names: Collection[str], field: str, code: str = "INVALID_STATE"
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise failure(field, "Expected an object", code)
    missing, unknown = [n for n in names if n not in value], [k for k in value if k not in names]
    if missing or unknown:
        raise failure(field, f"Missing fields {missing}, unknown fields {unknown}", code)
    return dict(value)
