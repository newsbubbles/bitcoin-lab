"""Correctly rounded ``pow`` with JavaScript's special cases.

The original took ``pow`` from the C library its JavaScript engine was built with, so its last bit depended
on the build. This one returns the double nearest to the true value on every machine. Where the two differ,
they differ by one unit in the last place: declared difference D-2.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal

_CONTEXT = Context(prec=40)
_EXACT_POWER_LIMIT = 64


def _special(x: float, y: float) -> float | None:
    """The cases with no rounding: zero, one, infinity and NaN."""
    if y == 0:
        return 1.0
    if math.isnan(x) or math.isnan(y) or (abs(x) == 1 and math.isinf(y)):
        return math.nan
    if x == 1:
        return 1.0
    odd = math.isfinite(y) and math.fmod(y, 2) in (1, -1)
    if x < 0 and math.isfinite(x) and math.isfinite(y) and y != math.floor(y):
        return math.nan
    if x == 0 or math.isinf(x) or math.isinf(y):
        size = math.inf if (abs(x) > 1) == (y > 0) else 0.0
        return math.copysign(size, x) if odd else size
    return None


def _exact_root(x: float) -> float | None:
    root = math.sqrt(x)
    top, bottom = root.as_integer_ratio()
    return root if (top * top, bottom * bottom) == x.as_integer_ratio() else None


def _positive(x: float, y: float) -> float:
    # Halve away fractional exponents while the root is exact, so exact results and ties are seen as such.
    while y != math.floor(y) and x != 1 and (root := _exact_root(x)) is not None:
        x, y = root, y * 2
    if y == math.floor(y) and abs(y) <= _EXACT_POWER_LIMIT:
        top, bottom = x.as_integer_ratio()
        if y < 0:
            top, bottom = bottom, top
        power = abs(int(y))
        try:
            return float(top**power / bottom**power)  # Python rounds integer division correctly.
        except OverflowError:
            return math.inf
    exponent = _CONTEXT.multiply(Decimal(y), _CONTEXT.ln(Decimal(x)))
    if exponent > 710:
        return math.inf
    if exponent < -746:
        return 0.0
    return float(_CONTEXT.exp(exponent))


def pow(x: float, y: float) -> float:  # noqa: A001
    """``x ** y`` with JavaScript rules. Never raises."""
    special = _special(x, y)
    if special is not None:
        return special
    size = _positive(abs(x), y)
    return -size if x < 0 and math.fmod(y, 2) != 0 else size
