"""Typed input fields. One declaration gives both the published schema and the strict reader.

- A number is decimal text, an integer or a ``Decimal``. A Python float is refused, because it has already
  lost digits. JSON numbers are read as ``Decimal``, so ``100.5`` in JSON stays exactly 100.5.
- Every declared field must be present unless it is optional. ``null`` means "not known" and is accepted only
  where a field says so. Neither one is ever read as zero.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from fractions import Fraction
from typing import Any, NoReturn, Protocol

from bitcoin_lab.capabilities.numbers import MAX_PLACES, Range, exactly, text
from bitcoin_lab.domain.errors import LabError

MAX_DIGITS = 78
"""A 256-bit integer has at most 78 decimal digits."""
_DECIMAL = re.compile(rf"-?(0|[1-9][0-9]{{0,77}})(\.[0-9]{{1,{MAX_PLACES}}})?")
_WHOLE = re.compile(r"-?(0|[1-9][0-9]{0,77})")
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_MOMENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def refuse(
    code: str, path: str | None, message: str, hint: str, details: Mapping[str, Any] | None = None
) -> NoReturn:
    raise LabError(code, path, message, hint, details)


def invalid(path: str, message: str, expected: str) -> NoReturn:
    refuse("INVALID_INPUT", path, message, f"Expected {expected}. Missing data is never read as zero.")


class Field(Protocol):
    def schema(self) -> dict[str, Any]: ...

    def read(self, value: Any, path: str) -> Any: ...


def _fraction(value: Any, path: str) -> Fraction:
    expected = f'a decimal number as text, such as "864.251", with at most {MAX_PLACES} decimal places'
    if isinstance(value, str) and _DECIMAL.fullmatch(value):
        return Fraction(value)
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) < 10**MAX_DIGITS:
        return Fraction(value)
    if isinstance(value, Decimal) and value.is_finite():
        exponent = value.as_tuple().exponent
        if isinstance(exponent, int) and exponent >= -MAX_PLACES and value.adjusted() < MAX_DIGITS:
            return Fraction(value)
    if isinstance(value, float):
        invalid(path, "A float has already lost digits", expected)
    invalid(path, "Not an exact number", expected)


@dataclass(frozen=True, slots=True)
class Quantity:
    """An exact number. ``ranged`` also takes ``{"low", "high"}``; ``unknown`` also takes null."""

    about: str
    minimum: Fraction | int | None = 0
    maximum: Fraction | int | None = None
    above_zero: bool = False
    ranged: bool = False
    unknown: bool = False

    def _one(self, value: Any, path: str) -> Fraction:
        number = _fraction(value, path)
        if self.above_zero and number <= 0:
            invalid(path, "The number must be above zero", "a number above zero")
        if self.minimum is not None and number < self.minimum:
            invalid(path, "The number is too small", f"at least {text(self.minimum)}")
        if self.maximum is not None and number > self.maximum:
            invalid(path, "The number is too large", f"at most {text(self.maximum)}")
        return number

    def read(self, value: Any, path: str) -> Range | None:
        if value is None and self.unknown:
            return None
        if self.ranged and isinstance(value, Mapping):
            ends = _RANGE_KEYS.read(value, path)
            low, high = self._one(ends["low"], f"{path}.low"), self._one(ends["high"], f"{path}.high")
            if low > high:
                invalid(path, "The low end is above the high end", "low at most high")
            return Range(low, high)
        return exactly(self._one(value, path))

    def schema(self) -> dict[str, Any]:
        number: dict[str, Any] = {"type": ["string", "number"], "pattern": f"^(?:{_DECIMAL.pattern})$"}
        choices = [number]
        if self.ranged:
            ends = {"low": number, "high": number}
            choices.append(
                {
                    "type": "object",
                    "properties": ends,
                    "required": ["low", "high"],
                    "additionalProperties": False,
                }
            )
        if self.unknown:
            choices.append({"type": "null"})
        limits = [] if not self.above_zero else ["above 0"]
        if self.minimum is not None and not self.above_zero:
            limits.append(f"at least {text(self.minimum)}")
        if self.maximum is not None:
            limits.append(f"at most {text(self.maximum)}")
        about = self.about + (f" ({', '.join(limits)})" if limits else "")
        if self.unknown:
            about += " Null means not known."
        return {"description": about, **(number if len(choices) == 1 else {"anyOf": choices})}


@dataclass(frozen=True, slots=True)
class Whole:
    """An exact integer in raw units. Send large ones as text."""

    about: str
    minimum: int = 0
    maximum: int = 2**256 - 1

    def read(self, value: Any, path: str) -> int:
        if isinstance(value, str) and _WHOLE.fullmatch(value):
            value = int(value)
        expected = f"an integer from {self.minimum} to {self.maximum}, as text if it is large"
        if type(value) is not int:
            invalid(path, "Not an exact integer", expected)
        if not self.minimum <= value <= self.maximum:
            invalid(path, "The integer is out of range", expected)
        return value

    def schema(self) -> dict[str, Any]:
        about = f"{self.about} ({self.minimum} to {self.maximum})"
        return {"description": about, "type": ["string", "integer"], "pattern": f"^(?:{_WHOLE.pattern})$"}


@dataclass(frozen=True, slots=True)
class WholeRange:
    """An exact integer, or the lowest and highest one that are possible."""

    about: str
    minimum: int = 0
    maximum: int = 2**256 - 1

    def read(self, value: Any, path: str) -> tuple[int, int]:
        one = Whole(self.about, self.minimum, self.maximum)
        if not isinstance(value, Mapping):
            number = one.read(value, path)
            return number, number
        ends = _RANGE_KEYS.read(value, path)
        low, high = one.read(ends["low"], f"{path}.low"), one.read(ends["high"], f"{path}.high")
        if low > high:
            invalid(path, "The low end is above the high end", "low at most high")
        return low, high

    def schema(self) -> dict[str, Any]:
        one = Whole(self.about, self.minimum, self.maximum).schema()
        ends = {"low": one, "high": one}
        pair = {
            "type": "object",
            "properties": ends,
            "required": ["low", "high"],
            "additionalProperties": False,
        }
        return {"description": one["description"], "anyOf": [one, pair]}


@dataclass(frozen=True, slots=True)
class Text:
    about: str
    pattern: str = r"\S(.{0,498}\S)?"

    def read(self, value: Any, path: str) -> str:
        if not isinstance(value, str) or not re.fullmatch(self.pattern, value):
            invalid(path, "Not the expected text", f"text that matches {self.pattern}")
        return value

    def schema(self) -> dict[str, Any]:
        return {"description": self.about, "type": "string", "pattern": f"^(?:{self.pattern})$"}


@dataclass(frozen=True, slots=True)
class Choice:
    about: str
    choices: tuple[str, ...]

    def read(self, value: Any, path: str) -> str:
        if not isinstance(value, str) or value not in self.choices:
            invalid(path, "Not one of the choices", "one of " + ", ".join(self.choices))
        return value

    def schema(self) -> dict[str, Any]:
        return {"description": self.about, "type": "string", "enum": list(self.choices)}


@dataclass(frozen=True, slots=True)
class Flag:
    about: str

    def read(self, value: Any, path: str) -> bool:
        if not isinstance(value, bool):
            invalid(path, "Not true or false", "true or false")
        return value

    def schema(self) -> dict[str, Any]:
        return {"description": self.about, "type": "boolean"}


@dataclass(frozen=True, slots=True)
class Day:
    about: str
    unknown: bool = False

    def read(self, value: Any, path: str) -> date | None:
        if value is None and self.unknown:
            return None
        if isinstance(value, str) and _DAY.fullmatch(value):
            try:
                return date.fromisoformat(value)
            except ValueError:
                pass
        invalid(path, "Not a calendar day", 'a day such as "2026-06-30"')

    def schema(self) -> dict[str, Any]:
        about = self.about + (" Null means not known." if self.unknown else "")
        return {"description": about, "type": ["string", "null"] if self.unknown else "string"}


@dataclass(frozen=True, slots=True)
class Moment:
    about: str

    def read(self, value: Any, path: str) -> datetime:
        if isinstance(value, str) and _MOMENT.fullmatch(value):
            try:
                return datetime.fromisoformat(value[:-1]).replace(tzinfo=UTC)
            except ValueError:
                pass
        invalid(path, "Not a UTC time", 'a UTC time such as "2026-06-30T23:59:59Z"')

    def schema(self) -> dict[str, Any]:
        return {"description": self.about, "type": "string", "pattern": f"^(?:{_MOMENT.pattern})$"}


@dataclass(frozen=True, slots=True)
class ListOf:
    about: str
    item: Field
    minimum: int = 0
    maximum: int = 1000

    def read(self, value: Any, path: str) -> list[Any]:
        if not isinstance(value, (list, tuple)):
            invalid(path, "Not a list", "a list")
        if not self.minimum <= len(value) <= self.maximum:
            invalid(path, "Wrong number of items", f"{self.minimum} to {self.maximum} items")
        return [self.item.read(v, f"{path}[{i}]") for i, v in enumerate(value)]

    def schema(self) -> dict[str, Any]:
        size = {"minItems": self.minimum, "maxItems": self.maximum}
        return {"description": self.about, "type": "array", "items": self.item.schema(), **size}


@dataclass(frozen=True, slots=True)
class Group:
    """An object. A field in ``optional`` may be left out; reading then gives None for it."""

    about: str
    fields: Mapping[str, Field]
    optional: frozenset[str] = field(default=frozenset())

    def read(self, value: Any, path: str) -> dict[str, Any]:
        if not isinstance(value, Mapping):
            invalid(path, "Not an object", "an object")
        for name in value:
            if name not in self.fields:
                invalid(f"{path}.{name}", "Unknown field", "one of " + ", ".join(self.fields))
        result: dict[str, Any] = {}
        for name, item in self.fields.items():
            if name in value:
                result[name] = item.read(value[name], f"{path}.{name}")
            elif name in self.optional:
                result[name] = None
            else:
                invalid(f"{path}.{name}", "The field is missing", item.schema()["description"].rstrip("."))
        return result

    def schema(self) -> dict[str, Any]:
        return {
            "description": self.about,
            "type": "object",
            "properties": {k: f.schema() for k, f in self.fields.items()},
            "required": [k for k in self.fields if k not in self.optional],
            "additionalProperties": False,
        }


@dataclass(frozen=True, slots=True)
class Kinds:
    """An object whose ``kind`` says which other fields it has."""

    about: str
    kinds: Mapping[str, Group]

    def read(self, value: Any, path: str) -> dict[str, Any]:
        if not isinstance(value, Mapping):
            invalid(path, "Not an object", "an object with a kind")
        kind = Choice(self.about, tuple(self.kinds)).read(value.get("kind"), f"{path}.kind")
        rest = {k: v for k, v in value.items() if k != "kind"}
        return {"kind": kind, **self.kinds[kind].read(rest, path)}

    def schema(self) -> dict[str, Any]:
        choices = []
        for kind, group in self.kinds.items():
            one = group.schema()
            one["properties"] = {"kind": {"type": "string", "enum": [kind]}, **one["properties"]}
            one["required"] = ["kind", *one["required"]]
            choices.append(one)
        return {"description": self.about, "anyOf": choices}


@dataclass(frozen=True, slots=True)
class _Ends:
    def read(self, value: Mapping[str, Any], path: str) -> Mapping[str, Any]:
        if set(value) != {"low", "high"}:
            invalid(path, "Not a range", 'an object with exactly "low" and "high"')
        return value


_RANGE_KEYS = _Ends()
