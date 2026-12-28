"""An integer too large for a double is refused by name, in operations and in direct calls."""

from collections.abc import Callable

import pytest

from bitcoin_lab.compat.text import dumps, to_wire
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.operations import execute_operation
from bitcoin_lab.receipts import digest
from bitcoin_lab.relationships.evaluate import evaluate_relationship
from bitcoin_lab.relationships.inverse import solve_relationship

HUGE = 10**1000
BOTH_SIGNS = pytest.mark.parametrize("value", [HUGE, -HUGE], ids=["positive", "negative"])


def evaluate(value: int) -> object:
    price, supply = {"value": value, "unit": "USD/BTC"}, {"value": 1, "unit": "BTC"}
    values = {"price_usd_per_btc": price, "priced_supply_btc": supply}
    return evaluate_relationship({"relationship": "market_value_identity", "values": values})


def solve(value: int) -> object:
    known = {"price_usd_per_btc": {"value": value, "unit": "USD/BTC"}}
    question = {"values": known, "missing": "priced_supply_btc", "target": {"value": 1, "unit": "USD"}}
    return solve_relationship({"relationship": "market_value_identity", **question})


@BOTH_SIGNS
def test_an_operation_names_the_field(value: int) -> None:
    with pytest.raises(LabError) as caught:
        execute_operation("run_scenario", {"scenario": {"overrides": {"etf": value}}})
    assert caught.value.code == "VALIDATION_ERROR"
    assert caught.value.field == "$.scenario.overrides.etf"
    assert caught.value.hint


@BOTH_SIGNS
def test_as_an_operation_name(value: int) -> None:
    with pytest.raises(LabError) as caught:
        execute_operation(value)
    assert caught.value.code == "UNKNOWN_OPERATION"


@BOTH_SIGNS
@pytest.mark.parametrize("call", [evaluate, solve])
def test_direct_relationship_calls(call: Callable[[int], object], value: int) -> None:
    with pytest.raises(LabError, match="Expected a finite number"):
        call(value)


def test_written_as_the_original_would() -> None:
    """JavaScript reads such a number as infinity, and writes infinity as null."""
    assert dumps([HUGE, -HUGE]) == "[null,null]"
    assert to_wire({"a": HUGE}) == {"a": None}
    assert digest([HUGE]) == digest([None])
