"""Exact numbers and ranges. Nothing here is a float, so no digit is lost."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor
from typing import Any

PLACES = 18
"""Decimal places, and also significant digits, that a quotient without an end keeps at least."""
MAX_PLACES = 120
"""A decimal number with an end is written in full up to this many places, and read up to this many."""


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


def _end(value: Fraction) -> int | None:
    """Decimal places of a number that has an end within ``MAX_PLACES``, else None."""
    twos = (value.denominator & -value.denominator).bit_length() - 1
    rest, fives = value.denominator >> twos, 0
    while rest % 5 == 0:
        rest, fives = rest // 5, fives + 1
    places = max(twos, fives)
    return places if rest == 1 and places <= MAX_PLACES else None


def _enough(value: Fraction) -> int:
    """Places that keep 18 decimal places and 18 significant digits, so nothing above zero becomes zero."""
    size = abs(value)
    zeros = 0
    if size and size < 1:
        zeros = max(0, len(str(size.denominator // size.numerator)) - 1)
    return PLACES + zeros


def _written(value: Fraction, rounding: Callable[[Fraction], int]) -> str:
    places = _end(value)
    if places is None:
        places = _enough(value)
    scaled = rounding(value * 10**places)
    whole, part = divmod(abs(scaled), 10**places)
    digits = f"{part:0{places}d}".rstrip("0") if places else ""
    return ("-" if scaled < 0 else "") + str(whole) + (f".{digits}" if digits else "")


def text(value: Fraction | int) -> str:
    """Decimal text. It is exact if the number has an end within 120 places, else rounded half to even."""
    return _written(Fraction(value), round)


def wire(value: Any, rounded: list[str] | None = None, path: str = "$") -> Any:
    """Plain JSON. Numbers become text. The ends of a range are rounded outward, never inward.

    The path of each single number that had to be rounded goes into ``rounded``.
    """
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, Range):
        if not value.known:
            return {"low": _written(value.low, floor), "high": _written(value.high, ceil)}
        value = value.low
    if isinstance(value, (int, Fraction)):
        number = Fraction(value)
        if rounded is not None and _end(number) is None:
            rounded.append(path)
        return text(number)
    if isinstance(value, Mapping):
        return {k: wire(v, rounded, f"{path}.{k}") for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [wire(v, rounded, f"{path}[{i}]") for i, v in enumerate(value)]
    raise TypeError(f"{type(value).__name__} has no exact JSON form")
