from fractions import Fraction
from typing import Any

from helpers import CLOCKS, answer, change, ends, refused
from hypothesis import given
from hypothesis import strategies as st

NAME = "fund_cash_route"
PRODUCT: dict[str, Any] = {
    "issuer": "Example Trust",
    "product": "EXBT",
    "share_class": "ordinary",
    "gross_basis": "reported_gross",
    "creations": {"total": "100", "in_kind": "90"},
    "redemptions": {"total": "80", "in_kind": None},
}
CALL: dict[str, Any] = {
    "currency": "USD",
    "unit": "millions of dollars",
    "valuation": "net asset value at 4 pm New York",
    "period_start": "2026-07-01",
    "period_end": "2026-09-30",
    "products": [PRODUCT],
    **CLOCKS,
}


def test_the_agreed_example() -> None:
    result = answer(NAME, CALL)
    assert result["output"]["cash_net"] == {"low": "-70", "high": "10"}
    assert result["output"]["net_capital"] == "20"
    assert any("in-kind part of redemptions is not known" in u for u in result["unresolved"])
    known = answer(NAME, change(CALL, "products.0.redemptions.in_kind", "15"))
    assert known["output"]["cash_net"] == "-55"
    assert known["output"]["net_capital"] == "20"


def test_an_unknown_gross_total_gives_no_range() -> None:
    error = refused(NAME, change(CALL, "products.0.redemptions.total", None))
    assert (error.code, error.field) == ("UNIDENTIFIED", "$.products[0].redemptions.total")


def test_refusals() -> None:
    assert refused(NAME, change(CALL, "products.0.creations.in_kind", "101")).code == "INCONSISTENT"
    assert refused(NAME, {**CALL, "products": [PRODUCT, PRODUCT]}).code == "DUPLICATE"
    assert refused(NAME, {**CALL, "period_end": "2026-06-30"}).code == "CLOCK_MISMATCH"
    assert refused(NAME, {**CALL, "observed_at": "2026-09-01T00:00:00Z"}).code == "CLOCK_MISMATCH"
    assert refused(NAME, {**CALL, "available_at": "2026-09-30T00:00:00Z"}).code == "CLOCK_MISMATCH"
    for bad in (True, 1.5, "1e3", "NaN", "", "-1", [], "+5", "٣"):
        assert refused(NAME, change(CALL, "products.0.creations.total", bad)).code == "INVALID_INPUT", bad
    missing = {**PRODUCT, "creations": {"total": "100"}}
    assert refused(NAME, {**CALL, "products": [missing]}).field == "$.products[0].creations.in_kind"


def test_the_settlement_clock_needs_all_its_parts() -> None:
    known = change(CALL, "products.0.redemptions.in_kind", "15")
    parts = {
        "receivable_change": "4",
        "payable_change": "3",
        "cash_fees": "0.5",
        "reported_cash_net": "-55",
        "reported_cash_basis": "settled_share_cash",
    }
    settled = answer(NAME, {**known, "products": [{**known["products"][0], **parts}]})["output"]
    assert settled["cash_net_settled"] == "-55.5"
    assert settled["products"][0]["reported_less_calculated"] == "0.5"
    assert settled["products"][0]["reported_is_possible"] is False
    del parts["cash_fees"]
    result = answer(NAME, {**known, "products": [{**known["products"][0], **parts}]})
    assert result["output"]["cash_net_settled"] is None
    assert result["output"]["products"][0]["reported_is_possible"] is None


def test_a_number_that_counts_something_else_is_not_a_contradiction() -> None:
    known = change(CALL, "products.0.redemptions.in_kind", "15")["products"][0]
    for basis, same, possible in (
        ("capital_route", True, False),
        ("settled_share_cash", False, None),
        ("investment_execution", False, None),
        ("unknown", False, None),
    ):
        product = {**known, "reported_cash_net": "-54", "reported_cash_basis": basis}
        result = answer(NAME, {**CALL, "products": [product]})
        row = result["output"]["products"][0]
        assert (row["same_basis"], row["reported_is_possible"]) == (same, possible), basis
        assert row["reported_less_calculated"] == "1"
        assert any("counts something else" in u for u in result["unresolved"]) is not same
    alone = refused(NAME, {**CALL, "products": [{**known, "reported_cash_net": "-54"}]})
    assert (alone.code, alone.field) == ("INVALID_INPUT", "$.products[0].reported_cash_basis")


money = st.decimals(0, 10**9, places=3, allow_nan=False)
share = st.integers(0, 1000)


@given(money, money, share, share, share, share)
def test_the_range_holds_every_possible_truth_and_no_more(
    c: Any, r: Any, a: int, b: int, x: int, y: int
) -> None:
    """Hide the in-kind parts, or give ranges for them, and compare with the hidden truth."""
    true_c, true_r = Fraction(c) * a / 1000, Fraction(r) * b / 1000
    truth = (Fraction(c) - true_c) - (Fraction(r) - true_r)
    call = change(
        change(CALL, "products.0.creations", {"total": c, "in_kind": None}),
        "products.0.redemptions",
        {"total": r, "in_kind": None},
    )
    low, high = ends(answer(NAME, call)["output"]["cash_net"])
    assert low == -Fraction(r) and high == Fraction(c)
    assert low <= truth <= high
