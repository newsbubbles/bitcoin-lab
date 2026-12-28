"""Bad values are refused where they enter, with the field named."""

import copy
from dataclasses import fields
from typing import Any

import pytest

from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import DEFAULTS
from bitcoin_lab.domain.state import DayInputs, Snapshot
from bitcoin_lab.engine.scenario import initialize
from bitcoin_lab.engine.step import step

BAD: list[Any] = [float("nan"), float("inf"), float("-inf"), True, "1", None, [1], 10**400]


@pytest.mark.parametrize("name", [f.name for f in fields(DayInputs) if f.name != "day"])
@pytest.mark.parametrize("value", BAD, ids=lambda v: repr(v)[:8])
def test_day_inputs(name: str, value: Any) -> None:
    with pytest.raises(LabError) as caught:
        DayInputs(1, **{name: value})
    assert caught.value.field == f"inputs.{name}"


@pytest.mark.parametrize("day", [0, 2, -1, 1.0, True, None])
def test_wrong_day(day: Any) -> None:
    with pytest.raises(LabError):
        step(initialize(DEFAULTS), DayInputs(day))


@pytest.mark.parametrize("name", ["issuance_btc", "rotation_btc"])
def test_negative_amounts_that_have_no_meaning(name: str) -> None:
    with pytest.raises(LabError):
        DayInputs(1, **{name: -1})


def paths(value: Any, prefix: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    if not isinstance(value, dict):
        return [prefix]
    return [p for k, v in value.items() for p in [(*prefix, k), *paths(v, (*prefix, k))]]


SAVED = initialize(DEFAULTS).to_dict()


@pytest.mark.parametrize("path", sorted(set(paths(SAVED))), ids=".".join)
def test_damaged_snapshots(path: tuple[str, ...]) -> None:
    def damaged() -> tuple[dict[str, Any], dict[str, Any]]:
        whole = copy.deepcopy(SAVED)
        inner = whole
        for name in path[:-1]:
            inner = inner[name]
        return whole, inner

    whole, inner = damaged()
    del inner[path[-1]]
    with pytest.raises(LabError):
        Snapshot.from_dict(whole)
    whole, inner = damaged()
    inner["surprise"] = 1
    with pytest.raises(LabError):
        Snapshot.from_dict(whole)
    for value in BAD:
        whole, inner = damaged()
        inner[path[-1]] = value
        with pytest.raises(LabError):
            Snapshot.from_dict(whole)


def test_snapshots_cannot_be_changed() -> None:
    start = initialize(DEFAULTS)
    with pytest.raises(AttributeError):
        start.state.price_usd = 1.0  # type: ignore[misc]
