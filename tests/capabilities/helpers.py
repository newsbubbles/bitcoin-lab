"""Shared parts of the capability tests."""

import json
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from bitcoin_lab.capabilities import run_capability
from bitcoin_lab.domain.errors import LabError

CLOCKS = {
    "source": "a made-up example",
    "observed_at": "2026-10-01T00:00:00Z",
    "available_at": "2026-10-02T00:00:00Z",
}


def answer(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    result = run_capability(name, arguments)
    return dict(result)


def refused(name: str, arguments: Mapping[str, Any]) -> LabError:
    with pytest.raises(LabError) as caught:
        run_capability(name, arguments)
    assert caught.value.hint
    return caught.value


def number(value: str) -> Fraction:
    return Fraction(value)


def ends(value: Any) -> tuple[Fraction, Fraction]:
    if isinstance(value, str):
        return Fraction(value), Fraction(value)
    return Fraction(value["low"]), Fraction(value["high"])


def change(arguments: Any, path: str, value: Any) -> Any:
    """A copy with one place changed. The path looks like ``products.0.creations.total``."""
    head, _, rest = path.partition(".")
    spot: Any = int(head) if isinstance(arguments, list) else head
    copy = list(arguments) if isinstance(arguments, list) else dict(arguments)
    copy[spot] = change(copy[spot], rest, value) if rest else value
    return copy


def records(name: str) -> Any:
    """Real public records, saved by the scripts in ``tools/evidence``."""
    return json.loads((Path(__file__).parent / "fixtures" / name).read_text(encoding="utf-8"))
