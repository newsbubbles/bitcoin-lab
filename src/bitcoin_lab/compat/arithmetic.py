"""Addition in the original's order."""

from collections.abc import Iterable


def total(values: Iterable[float]) -> float:
    """Plain left-to-right addition. The built-in ``sum`` rounds differently on newer Pythons."""
    result = 0.0
    for value in values:
        result += value
    return result
