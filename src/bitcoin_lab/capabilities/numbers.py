"""Exact numbers and ranges. Nothing here is a float, so no digit is lost."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

PLACES = 18
"""Decimal places kept when a quotient has no short decimal form."""
_SCALE = 10**PLACES


@dataclass(frozen=True, slots=True)
class Range:
    """Every value from ``low`` to ``high`` is possible. A known value has equal ends."""

    low: Fraction
    high: Fraction

    def __post_init__(self) -> None:
        if self.low > self.high:
            raise ValueError("The low end is above the high end")

    @property
    def known(self) -> bool:
        return self.low == self.high

    def __add__(self, other: Range) -> Range:
        return Range(self.low + other.low, self.high + other.high)

    def __sub__(self, other: Range) -> Range:
        return Range(self.low - other.high, self.high - other.low)

    def times(self, factor: Range) -> Range:
        ends = [a * b for a in (self.low, self.high) for b in (factor.low, factor.high)]
        return Range(min(ends), max(ends))

    def over(self, divisor: Range) -> Range:
        """The divisor must be above zero."""
        if divisor.low <= 0:
            raise ZeroDivisionError("The divisor can be zero")
        return self.times(Range(1 / divisor.high, 1 / divisor.low))


def exactly(value: Fraction | int) -> Range:
    return Range(Fraction(value), Fraction(value))


ZERO = exactly(0)


def total(parts: Iterable[Range]) -> Range:
    """The sum. It is the exact set of possible sums only if the parts do not depend on each other."""
    result = ZERO
    for part in parts:
        result = result + part
    return result


def _scaled_text(scaled: int) -> str:
    whole, part = divmod(abs(scaled), _SCALE)
    digits = f"{part:0{PLACES}d}".rstrip("0")
    return ("-" if scaled < 0 else "") + str(whole) + (f".{digits}" if digits else "")


def text(value: Fraction | int) -> str:
    """Decimal text, exact when it fits in 18 places, else rounded half to even."""
    return _scaled_text(round(Fraction(value) * _SCALE))


def _floor_text(value: Fraction) -> str:
    return _scaled_text((value * _SCALE).__floor__())


def _ceil_text(value: Fraction) -> str:
    return _scaled_text((value * _SCALE).__ceil__())


def wire(value: Any) -> Any:
    """Plain JSON. Numbers become text. The ends of a range are rounded outward, never inward."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, Range):
        if value.known:
            return text(value.low)
        return {"low": _floor_text(value.low), "high": _ceil_text(value.high)}
    if isinstance(value, (int, Fraction)):
        return text(value)
    if isinstance(value, Mapping):
        return {k: wire(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [wire(v) for v in value]
    raise TypeError(f"{type(value).__name__} has no exact JSON form")
