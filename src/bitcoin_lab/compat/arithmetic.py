"""Addition in the original's order, and the reading of whole numbers."""

import math
from collections.abc import Iterable


def total(values: Iterable[float]) -> float:
    """Plain left-to-right addition. The built-in ``sum`` rounds differently on newer Pythons."""
    result = 0.0
    for value in values:
        result += value
    return result


def as_double(value: float) -> float:
    """The nearest double. An integer too large for one becomes infinity, as in JavaScript."""
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf
