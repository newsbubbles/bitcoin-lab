"""The shared edge of every capability: no digit is lost in silence, and no input ends in a raw exception."""

import json
from decimal import Decimal
from fractions import Fraction
from typing import Any

import pytest
from helpers import answer, change, refused
from hypothesis import given
from hypothesis import strategies as st
from test_funds import CALL

from bitcoin_lab.adapters.service import CapabilityService
from bitcoin_lab.capabilities.numbers import Range, exactly, text, wire
from bitcoin_lab.domain.errors import LabError

FUND = "fund_cash_route"


def cash_only(total: Any) -> dict[str, Any]:
    call = change(CALL, "products.0.creations", {"total": total, "in_kind": "0"})
    return dict(change(call, "products.0.redemptions", {"total": "0", "in_kind": "0"}))


def test_a_small_amount_never_becomes_zero() -> None:
    for tiny in ("0.0000000000000000001", "0." + "0" * 35 + "1", "0." + "0" * 119 + "1"):
        result = answer(FUND, cash_only(tiny))
        assert result["output"]["cash_net"] == tiny
        assert result["rounded"] == []
    too_fine = refused(FUND, cash_only("0." + "0" * 120 + "1"))
    assert (too_fine.code, too_fine.field) == ("INVALID_INPUT", "$.products[0].creations.total")


@given(st.fractions())
def test_text_is_exact_or_close_and_says_which(value: Fraction) -> None:
    rounded: list[str] = []
    written = Fraction(wire(value, rounded))
    assert (written == value) is (rounded == [])
    assert (written == 0) is (value == 0)
    assert abs(written - value) <= Fraction(1, 2 * 10**18)
    assert abs(written - value) * 10**17 <= abs(value)


@given(st.fractions(), st.fractions())
def test_the_ends_of_a_range_go_outward(a: Fraction, b: Fraction) -> None:
    low, high = sorted((a, b))
    if low < high:
        out = wire(Range(low, high))
        assert Fraction(out["low"]) <= low and high <= Fraction(out["high"])


def test_a_quotient_without_an_end_is_named() -> None:
    rounded: list[str] = []
    out = wire({"a": [exactly(Fraction(1, 3))], "b": Fraction(1, 8), "c": Fraction(1, 3 * 10**30)}, rounded)
    assert out == {"a": ["0." + "3" * 18], "b": "0.125", "c": "0." + "0" * 30 + "3" * 18}
    assert rounded == ["$.a[0]", "$.c"]
    assert text(2**256 - 1) == str(2**256 - 1)


HUGE = 10**5000


def test_a_huge_number_is_a_normal_refusal() -> None:
    for huge in (HUGE, -HUGE, 10**400, Decimal(HUGE), Decimal("1e-5000"), Decimal("1e999999")):
        error = refused(FUND, cash_only(huge))
        assert (error.code, error.field) == ("INVALID_INPUT", "$.products[0].creations.total")


def test_strange_input_is_a_normal_refusal() -> None:
    deep: Any = []
    for _ in range(100_000):
        deep = [deep]
    for bad in (deep, {1: 2}, {"a": object()}, {"a": HUGE}, HUGE, b"x", {1, 2}):
        assert refused(FUND, bad).code == "INVALID_INPUT"
    assert refused(FUND, {**CALL, "note": HUGE}).field == "$.note"


def test_json_text_at_its_limits() -> None:
    service = CapabilityService()
    text_in = json.dumps(cash_only("SPOT")).replace('"SPOT"', "1" + "0" * 5000)
    with pytest.raises(LabError) as caught:
        service.invoke(FUND, service.read(text_in))
    assert (caught.value.code, caught.value.field) == ("INVALID_INPUT", "$.products[0].creations.total")
    with pytest.raises(LabError) as caught:
        service.read("[" * 90_000)
    assert caught.value.code == "INVALID_JSON"
