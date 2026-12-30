"""JSON text, number formatting and fingerprints that match the original Lab character for character."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from bitcoin_lab.compat.arithmetic import as_double

_SURROGATE = re.compile("[\ud800-\udfff]")
_ARRAY_INDEX = re.compile(r"0|[1-9][0-9]{0,9}")
_MAX_INDEX = 2**32 - 2


def number_text(value: float) -> str:
    """Format a finite number the way JavaScript's ``String(value)`` does."""
    x = float(value)
    if x == 0:
        return "0"
    text = repr(x)
    if "e" not in text:
        return text[:-2] if text.endswith(".0") else text
    sign = "-" if x < 0 else ""
    mantissa, _, exponent = text.lstrip("-").partition("e")
    whole, _, fraction = mantissa.partition(".")
    digits = (whole + fraction).rstrip("0")
    point = int(exponent) + len(whole)
    if len(digits) <= point <= 21:
        return sign + digits.ljust(point, "0")
    if 0 < point <= 21:
        return sign + digits[:point] + "." + digits[point:]
    if -6 < point <= 0:
        return sign + "0." + "0" * -point + digits
    tail = "." + digits[1:] if len(digits) > 1 else ""
    return f"{sign}{digits[0]}{tail}e{'+' if point > 0 else '-'}{abs(point - 1)}"


def quote(text: str) -> str:
    return _SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", json.dumps(text, ensure_ascii=False))


def _scalar(value: object) -> str | None:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        return quote(value)
    if isinstance(value, (int, float)):
        return number_text(value) if math.isfinite(as_double(value)) else "null"
    return None


def _join(parts: Iterable[str], brackets: str, indent: int, level: int) -> str:
    items = list(parts)
    if not items:
        return brackets
    if not indent:
        return brackets[0] + ",".join(items) + brackets[1]
    inner, outer = "\n" + " " * (indent * (level + 1)), "\n" + " " * (indent * level)
    return brackets[0] + inner + ("," + inner).join(items) + outer + brackets[1]


def dumps(value: object, indent: int = 0, _level: int = 0) -> str:
    """``JSON.stringify(value, null, indent)``. A number that is not finite becomes null."""
    scalar = _scalar(value)
    if scalar is not None:
        return scalar
    if isinstance(value, Mapping):
        colon = ": " if indent else ":"
        return _join(
            (quote(k) + colon + dumps(v, indent, _level + 1) for k, v in value.items()), "{}", indent, _level
        )
    if isinstance(value, (list, tuple)):
        return _join((dumps(v, indent, _level + 1) for v in value), "[]", indent, _level)
    raise TypeError(f"Cannot write {type(value).__name__} as JSON")


def utf16_key(text: str) -> bytes:
    """Sort key for JavaScript string order."""
    return text.encode("utf-16-be", "surrogatepass")


def utf16_length(text: str) -> int:
    return len(utf16_key(text)) // 2


def utf16_prefix(text: str, units: int) -> str:
    return utf16_key(text)[: units * 2].decode("utf-16-be", "surrogatepass")


def stable_dumps(value: object) -> str:
    """JSON with every object's keys sorted, so equal content gives equal text."""
    if isinstance(value, Mapping):
        keys = sorted(value, key=utf16_key)
        return "{" + ",".join(f"{quote(k)}:{stable_dumps(value[k])}" for k in keys) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(stable_dumps(v) for v in value) + "]"
    return dumps(value)


def legacy_fingerprint(value: object) -> str:
    """The original 32-bit FNV-1a fingerprint. It finds accidents; it does not prove integrity.

    It reads only the first UTF-16 unit of each character, so different emoji can collide.
    """
    word = 2166136261
    for character in stable_dumps(value):
        code = ord(character)
        if code > 0xFFFF:
            code = 0xD800 + ((code - 0x10000) >> 10)
        word = ((word ^ code) * 16777619) & 0xFFFFFFFF
    return f"{word:08x}"


def display(value: object) -> str:
    """``String(value)`` for a JSON value."""
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        return "[object Object]"
    if isinstance(value, (list, tuple)):
        return ",".join("" if v is None else display(v) for v in value)
    return dumps(value)


def _key_order(keys: Iterable[str]) -> list[str]:
    """JavaScript puts array-index keys first, in numeric order, then the rest in insertion order."""
    names = list(keys)
    index = [k for k in names if _ARRAY_INDEX.fullmatch(k) and int(k) <= _MAX_INDEX]
    if not index:
        return names
    chosen = set(index)
    return sorted(index, key=int) + [k for k in names if k not in chosen]


def normalize(value: Any) -> Any:
    """Copy a JSON value into the form the Lab computes with: every number is a double.

    The copy means a caller's data is never changed or shared.
    """
    if value is None or isinstance(value, (bool, str, float)):
        return value
    if isinstance(value, int):
        return as_double(value)
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("JSON object keys must be strings")
        return {k: normalize(value[k]) for k in _key_order(value)}
    if isinstance(value, (list, tuple)):
        return [normalize(v) for v in value]
    raise TypeError(f"{type(value).__name__} is not a JSON value")


def to_wire(value: Any) -> Any:
    """Turn a computed value into what ``json.loads`` of its JSON text would give."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(as_double(value)):
            return None
        return int(value) if value == int(value) and abs(value) < 1e21 else value
    if isinstance(value, Mapping):
        return {k: to_wire(v) for k, v in value.items()}
    return [to_wire(v) for v in value]


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def loads(text: str) -> Any:
    """Parse strict JSON the way the original does: every number is a double, NaN and Infinity are refused."""
    return normalize(json.loads(text, parse_constant=_reject_constant, parse_int=float))


def _whole_number(text: str) -> int | Decimal:
    """Python does not turn thousands of digits into an integer. A decimal keeps them for the field check."""
    return int(text) if len(text) <= 400 else Decimal(text)


def loads_exact(text: str) -> Any:
    """Parse strict JSON without loss: integers stay integers and other numbers become ``Decimal``."""
    try:
        return json.loads(text, parse_constant=_reject_constant, parse_float=Decimal, parse_int=_whole_number)
    except RecursionError as error:
        raise ValueError("The JSON is nested too deeply") from error
