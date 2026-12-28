"""exp and log with the exact rounding the original Lab got from its JavaScript engine.

Python's ``math`` module uses the platform C library. That differs from the original in the last bit
for some inputs, and it can differ between machines. These are ports of the FreeBSD/Sun fdlibm
algorithms, which need only basic IEEE-754 double arithmetic, so they give the same bits everywhere.

Original notice: Copyright (C) 1993, 2004 by Sun Microsystems, Inc. All rights reserved.
Permission to use, copy, modify, and distribute this software is freely granted, provided that this
notice is preserved.

Results follow IEEE conventions: overflow gives infinity and an invalid domain gives NaN. Nothing raises.
"""

# ruff: noqa: PLR0911, PLR0912
from __future__ import annotations

import math
import struct

_INF = math.inf
_NAN = math.nan
_LN2_HI = 6.93147180369123816490e-01
_LN2_LO = 1.90821492927058770002e-10
_INV_LN2 = 1.44269504088896338700e00
_P1 = 1.66666666666666019037e-01
_P2 = -2.77777777770155933842e-03
_P3 = 6.61375632143793436117e-05
_P4 = -1.65339022054652515390e-06
_P5 = 4.13813679705723846039e-08
_WORDS = struct.Struct(">iI")
_DOUBLE = struct.Struct(">d")


def _words(x: float) -> tuple[int, int]:
    """The signed high word and unsigned low word of a double."""
    high, low = _WORDS.unpack(_DOUBLE.pack(x))
    return high, low


def _from_words(high: int, low: int) -> float:
    high &= 0xFFFFFFFF
    value: float = _DOUBLE.unpack(struct.pack(">II", high, low))[0]
    return value


def exp(x: float) -> float:
    if math.isnan(x):
        return x
    if x > 7.09782712893383973096e02:
        return _INF
    if x < -7.45133219101941108420e02:
        return 0.0
    hx = _words(x)[0] & 0x7FFFFFFF
    k = 0
    hi = lo = 0.0
    if hx > 0x3FD62E42:  # |x| > 0.5 ln 2
        if hx < 0x3FF0A2B2:  # |x| < 1.5 ln 2
            if x == 1.0:
                return 2.718281828459045
            if x > 0:
                hi, lo, k = x - _LN2_HI, _LN2_LO, 1
            else:
                hi, lo, k = x + _LN2_HI, -_LN2_LO, -1
        else:
            k = int(_INV_LN2 * x + (0.5 if x > 0 else -0.5))
            hi, lo = x - k * _LN2_HI, k * _LN2_LO
        x = hi - lo
    elif hx < 0x3E300000:  # |x| < 2**-28
        return 1.0 + x
    t = x * x
    c = x - t * (_P1 + t * (_P2 + t * (_P3 + t * (_P4 + t * _P5))))
    if k == 0:
        return 1.0 - ((x * c) / (c - 2.0) - x)
    y = 1.0 - ((lo - (x * c) / (2.0 - c)) - hi)
    if k == 1024:
        return y * 2.0 * 2.0**1023
    if k >= -1021:
        return y * math.ldexp(1.0, k)
    return y * math.ldexp(1.0, k + 1000) * 2.0**-1000


def log(x: float) -> float:
    if math.isnan(x):
        return x
    if x < 0:
        return _NAN
    if x == 0:
        return -_INF
    if x == _INF:
        return x
    hx, lx = _words(x)
    k = 0
    if hx < 0x00100000:  # subnormal
        k = -54
        hx, lx = _words(x * 2.0**54)
    k += (hx >> 20) - 1023
    hx &= 0x000FFFFF
    i = (hx + 0x95F64) & 0x100000
    x = _from_words(hx | (i ^ 0x3FF00000), lx)
    k += i >> 20
    f = x - 1.0
    dk = float(k)
    if (0x000FFFFF & (2 + hx)) < 3:  # |f| < 2**-20
        if f == 0:
            return 0.0 if k == 0 else dk * _LN2_HI + dk * _LN2_LO
        r = f * f * (0.5 - 0.33333333333333333 * f)
        return f - r if k == 0 else dk * _LN2_HI - ((r - dk * _LN2_LO) - f)
    s = f / (2.0 + f)
    z = s * s
    w = z * z
    t1 = w * (3.999999999940941908e-01 + w * (2.222219843214978396e-01 + w * 1.531383769920937332e-01))
    t2 = z * (
        6.666666666666735130e-01
        + w * (2.857142874366239149e-01 + w * (1.818357216161805012e-01 + w * 1.479819860511658591e-01))
    )
    r = t2 + t1
    if ((hx - 0x6147A) | (0x6B851 - hx)) > 0:
        hfsq = 0.5 * f * f
        if k == 0:
            return f - (hfsq - s * (hfsq + r))
        return dk * _LN2_HI - ((hfsq - (s * (hfsq + r) + dk * _LN2_LO)) - f)
    if k == 0:
        return f - s * (f - r)
    return dk * _LN2_HI - ((s * (f - r) - dk * _LN2_LO) - f)
