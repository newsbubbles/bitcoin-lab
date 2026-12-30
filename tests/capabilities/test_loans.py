from datetime import date
from fractions import Fraction
from typing import Any

import pytest
from helpers import CLOCKS, answer, change, ends, number, refused
from hypothesis import given
from hypothesis import strategies as st

from bitcoin_lab.capabilities.loans import DAY_COUNTS, year_part

BALANCE, COLLATERAL, BRIDGE = "loan_balance", "collateral_position", "cash_bridge"
LOAN: dict[str, Any] = {
    "loan": "Example Bank, credit line",
    "currency": "USD",
    "unit": "dollars",
    "start": "2026-01-01",
    "end": "2026-04-01",
    "opening_principal": "1000000",
    "opening_interest": "0",
    "day_count": "actual/360",
    "rates": [{"from": "2025-12-01", "yearly_rate": "0.08"}],
    "events": [],
    **CLOCKS,
}
NOW = "2026-09-30T20:00:00Z"
CALL: dict[str, Any] = {
    "loan": "Example Bank, credit line",
    "debt": {"amount": "40", "currency": "USD", "at": NOW},
    "mark": {"price": "1", "currency": "USD", "at": NOW},
    "lots": [
        {"name": "pledged", "btc": "50", "status": "pledged_eligible", "haircut": "0", "at": NOW},
        {"name": "free", "btc": "20", "status": "unpledged", "haircut": "0", "at": NOW},
    ],
    "levels": [
        {
            "name": "back to 75%",
            "basis": "what_if",
            "trigger": "unknown",
            "conditions_met": "unknown",
            "ltv": "0.75",
            "restore_to_ltv": "0.75",
            "notice_hours": None,
            "top_up_haircut": None,
        }
    ],
    **CLOCKS,
}
CASH: dict[str, Any] = {
    "company": "Example Corp",
    "currency": "USD",
    "unit": "millions of dollars",
    "start": "2026-06-30",
    "end": "2026-09-30",
    "opening_cash": "100",
    "restricted_at_end": "5",
    "committed_at_end": "10",
    "flows": [
        {
            "kind": "stock_sold",
            "label": "at the market",
            "amount": "50",
            "settled_on": "2026-08-01",
            "fees": "taken_out",
        },
        {"kind": "bitcoin_bought", "label": "August", "amount": "60", "settled_on": "2026-08-02"},
        {
            "kind": "dividend",
            "label": "preferred, August",
            "per_share": "1.25",
            "eligible_shares": "2000000",
            "units_per_amount": "1000000",
            "record_on": "2026-08-15",
            "settled_on": "2026-08-31",
            "paid_in_cash": True,
        },
    ],
    **CLOCKS,
}


def test_interest_by_each_day_count() -> None:
    days = {
        "actual/360": Fraction(90, 360),
        "actual/365": Fraction(90, 365),
        "actual/actual": Fraction(90, 365),
        "30/360": Fraction(90, 360),
    }
    for rule in DAY_COUNTS:
        output = answer(BALANCE, {**LOAN, "day_count": rule})["output"]
        assert abs(number(output["interest_of_window"]) - 80000 * days[rule]) < Fraction(1, 10**17)
        assert output["principal"] == output["average_principal"] == "1000000"
    assert year_part(date(2027, 12, 31), date(2028, 1, 2), "actual/actual") == Fraction(1, 365) + Fraction(
        1, 366
    )
    assert year_part(date(2026, 1, 31), date(2026, 3, 31), "30/360") == Fraction(60, 360)


def test_a_balance_through_every_kind_of_event() -> None:
    events = [
        {"kind": "draw", "on": "2026-01-31", "amount": "1000000"},
        {"kind": "interest_added", "on": "2026-03-02", "amount": "10000"},
        {"kind": "interest_paid", "on": "2026-03-02", "amount": "5000"},
        {"kind": "repay", "on": "2026-03-02", "amount": "1010000"},
    ]
    output = answer(BALANCE, {**LOAN, "events": events, "reported_interest": "26666.67"})["output"]
    # 30 days on 1m, 30 days on 2m, 30 days on 1m, at 8% over 360 days
    assert output["interest_of_window"] == "26666.666666666666666667"
    assert output["principal"] == "1000000"
    assert output["interest_owed"] == "11666.666666666666666667"
    assert output["debt"] == "1011666.666666666666666667"
    assert abs(number(output["reported_less_calculated"]) - Fraction(1, 300)) < Fraction(1, 10**17)


def test_a_rate_that_changes_or_is_a_range() -> None:
    rates = [*LOAN["rates"], {"from": "2026-01-31", "yearly_rate": {"low": "0.04", "high": "0.05"}}]
    low, high = ends(answer(BALANCE, {**LOAN, "rates": rates})["output"]["interest_of_window"])
    assert abs(low - (Fraction(80000, 12) + Fraction(40000 * 60, 360))) < Fraction(1, 10**17)
    assert abs(high - (Fraction(80000, 12) + Fraction(50000 * 60, 360))) < Fraction(1, 10**17)


def test_balance_refusals() -> None:
    def event(kind: str, on: str, amount: str) -> dict[str, Any]:
        return {**LOAN, "events": [{"kind": kind, "on": on, "amount": amount}]}

    assert refused(BALANCE, event("repay", "2026-02-01", "1000001")).code == "INCONSISTENT"
    assert refused(BALANCE, event("interest_paid", "2026-01-01", "1")).code == "INCONSISTENT"
    assert refused(BALANCE, event("draw", "2026-04-02", "1")).code == "CLOCK_MISMATCH"
    assert refused(BALANCE, event("draw", "2026-02-01", "0")).code == "INVALID_INPUT"
    assert refused(BALANCE, change(LOAN, "rates.0.from", "2026-01-02")).code == "CLOCK_MISMATCH"
    assert refused(BALANCE, change(LOAN, "rates.0.yearly_rate", None)).code == "UNIDENTIFIED"
    assert refused(BALANCE, {**LOAN, "end": "2025-12-01"}).code == "CLOCK_MISMATCH"
    later = [*LOAN["rates"], {"from": "2026-06-01", "yearly_rate": None}]
    assert answer(BALANCE, {**LOAN, "rates": later})["output"]["interest_of_window"] == "20000"


@given(
    st.lists(st.tuples(st.integers(0, 90), st.integers(1, 10**6)), max_size=8), st.sampled_from(DAY_COUNTS)
)
def test_draws_add_up(draws: list[tuple[int, int]], rule: str) -> None:
    """The interest of several draws is the sum of the interest of each draw alone."""
    first = date(2026, 1, 1).toordinal()
    events = [
        {"kind": "draw", "on": date.fromordinal(first + d).isoformat(), "amount": a} for d, a in sorted(draws)
    ]
    call = {**LOAN, "opening_principal": "0", "day_count": "actual/365" if rule == "30/360" else rule}
    whole = number(answer(BALANCE, {**call, "events": events})["output"]["interest_of_window"])
    parts = [number(answer(BALANCE, {**call, "events": [e]})["output"]["interest_of_window"]) for e in events]
    assert abs(whole - sum(parts)) <= Fraction(len(parts) + 1, 10**18)


def test_only_pledged_coins_count() -> None:
    output = answer(COLLATERAL, CALL)["output"]
    assert output["ltv"] == "0.8"
    assert output["not_counted"] == [{"name": "free", "btc": "20", "status": "unpledged"}]
    level = output["levels"][0]
    assert level["collateral_value_to_restore"] == "3.333333333333333333"
    assert level["reached"] is True
    assert level["debt_headroom"] == "-2.5"
    assert level["price_at_level"] == "1.066666666666666667"


def test_a_top_up_is_due_only_by_contract() -> None:
    result = answer(COLLATERAL, CALL)
    assert result["output"]["levels"][0]["top_up_is_due"] is None
    assert any("what-if" in u for u in result["unresolved"])
    call = {**CALL["levels"][0], "basis": "contract", "trigger": "margin_call"}

    def due(**more: Any) -> tuple[Any, str]:
        found = answer(COLLATERAL, {**CALL, "levels": [{**call, **more}]})
        return found["output"]["levels"][0]["top_up_is_due"], " ".join(found["unresolved"])

    met = {"conditions_met": "yes", "notice_hours": "24"}
    assert due(**met)[0] is True
    assert due(conditions_met="no")[0] is False
    assert due(ltv="0.9")[0] is False  # The position is at 80%.
    assert due(**met, ltv=None)[0] is None
    for unknown, note in (({"conditions_met": "unknown"}, "conditions"), ({"notice_hours": None}, "notice")):
        value, notes = due(**{**met, **unknown})
        assert value is None
        assert note in notes
    assert any("No contract level" in u for u in answer(COLLATERAL, {**CALL, "levels": []})["unresolved"])


@pytest.mark.parametrize("trigger", ["initial", "liquidation", "release", "unknown"])
def test_a_reached_level_of_another_kind_is_not_a_top_up(trigger: str) -> None:
    """The name of a level is free text, so it decides nothing."""
    level = {
        **CALL["levels"][0],
        "name": "margin call",
        "basis": "contract",
        "trigger": trigger,
        "conditions_met": "yes",
        "notice_hours": "24",
    }
    result = answer(COLLATERAL, {**CALL, "levels": [level]})
    found = result["output"]["levels"][0]
    assert (found["reached"], found["top_up_is_due"]) == (True, None)
    assert any("not a margin call" in u for u in result["unresolved"])


def test_new_coins_have_their_own_haircut() -> None:
    def restore(haircut: Any) -> Any:
        level = {**CALL["levels"][0], "restore_to_ltv": "0.5", "top_up_haircut": haircut}
        return answer(COLLATERAL, {**CALL, "levels": [level]})["output"]["levels"][0]

    assert (restore(None)["effective_btc_to_restore"], restore(None)["btc_to_restore"]) == ("30", None)
    assert restore("0")["btc_to_restore"] == "30"
    assert restore("0.25")["btc_to_restore"] == "40"
    assert restore("1")["btc_to_restore"] is None  # Coins that do not count can never restore it.


def test_a_position_cannot_be_seen_before_its_time() -> None:
    error = refused(COLLATERAL, {**CALL, "observed_at": "2026-09-30T19:59:59Z"})
    assert (error.code, error.field) == ("CLOCK_MISMATCH", "$.observed_at")
    assert answer(COLLATERAL, {**CALL, "observed_at": NOW})


def test_an_unknown_pledge_gives_a_range() -> None:
    output = answer(COLLATERAL, change(CALL, "lots.1.status", "unknown"))["output"]
    low, high = ends(output["ltv"])
    assert high == Fraction(4, 5)
    assert abs(low - Fraction(40, 70)) < Fraction(1, 10**17)
    assert output["levels"][0]["reached"] is None
    only = change(CALL, "lots.0.status", "unknown")
    result = answer(COLLATERAL, only)["output"]
    assert (result["ltv"], result["ltv_at_least"]) == (None, "0.8")


def test_collateral_refusals() -> None:
    late = "2026-09-30T21:00:00Z"
    for path in ("debt.at", "mark.at", "lots.1.at"):
        assert refused(COLLATERAL, change(CALL, path, late)).code == "CLOCK_MISMATCH"
    euro = change(CALL, "debt.currency", "EUR")
    assert refused(COLLATERAL, euro).code == "UNIDENTIFIED"
    rate = {"debt_per_mark": "0.8", "at": NOW}
    assert answer(COLLATERAL, {**euro, "exchange_rate": rate})["output"]["ltv"] == "1"
    assert refused(COLLATERAL, {**euro, "exchange_rate": {**rate, "at": late}}).code == "CLOCK_MISMATCH"
    assert refused(COLLATERAL, {**CALL, "exchange_rate": rate}).code == "INCONSISTENT"
    assert refused(COLLATERAL, {**CALL, "lots": [CALL["lots"][1]]}).code == "UNIDENTIFIED"
    assert refused(COLLATERAL, {**CALL, "lots": [CALL["lots"][0]] * 2}).code == "DUPLICATE"


@given(st.integers(1, 10**9), st.integers(1, 10**9), st.integers(1, 10**6), st.integers(1, 99))
def test_the_level_and_its_price_agree(debt: int, btc: int, price: int, percent: int) -> None:
    """At the price of the level, the loan-to-value is the level. After the top-up it is, too."""
    call = change(change(change(CALL, "debt.amount", debt), "lots.0.btc", btc), "mark.price", price)
    ltv = {**CALL["levels"][0], "ltv": f"0.{percent:02d}", "restore_to_ltv": f"0.{percent:02d}"}
    output = answer(COLLATERAL, {**call, "levels": [ltv]})["output"]
    level, limit = output["levels"][0], Fraction(percent, 100)
    assert abs(number(level["price_at_level"]) * btc * limit - debt) <= btc * Fraction(1, 10**18)
    assert level["reached"] is (Fraction(debt, btc * price) >= limit)
    more = number(level["collateral_value_to_restore"])
    if level["reached"]:
        assert abs(debt / (btc * price + more) - limit) < Fraction(1, 10**9)
    else:
        assert more == 0


def test_a_cash_bridge() -> None:
    output = answer(BRIDGE, {**CASH, "reported_closing_cash": "87"})["output"]
    assert output["closing_cash"] == "87.5"
    assert output["free_cash"] == "72.5"
    assert output["by_kind"] == {"bitcoin_bought": "-60", "dividend": "-2.5", "stock_sold": "50"}
    assert output["reported_less_calculated"] == "-0.5"


def test_a_dividend_counts_only_when_it_is_paid() -> None:
    def closing(**changes: Any) -> Any:
        flows = [*CASH["flows"][:2], {**CASH["flows"][2], **changes}]
        return answer(BRIDGE, {**CASH, "flows": flows})["output"]["closing_cash"]

    assert closing(settled_on="2026-10-01") == "90"
    assert closing(settled_on=None) == {"low": "87.5", "high": "90"}
    assert closing(settled_on=None, record_on=None) == {"low": "87.5", "high": "90"}
    assert closing(settled_on=None, record_on="2026-10-01") == "90"
    assert closing(paid_in_cash=False) == "90"
    assert closing(eligible_shares={"low": "1000000", "high": "2000000"}) == {"low": "87.5", "high": "88.75"}


def test_bridge_refusals() -> None:
    assert refused(BRIDGE, change(CASH, "flows.2.settled_on", "2026-08-14")).code == "CLOCK_MISMATCH"
    assert refused(BRIDGE, {**CASH, "flows": [CASH["flows"][0]] * 2}).code == "DUPLICATE"
    assert refused(BRIDGE, change(CASH, "flows.0.amount", None)).code == "INVALID_INPUT"
    assert refused(BRIDGE, change(CASH, "flows.0.kind", "gift")).code == "INVALID_INPUT"
    assert answer(BRIDGE, {**CASH, "committed_at_end": None})["output"]["free_cash"] is None


def test_cash_cannot_end_below_zero() -> None:
    result = answer(BRIDGE, change(CASH, "flows.1.amount", "160"))
    output = result["output"]
    assert (output["opening_plus_flows"], output["financing_gap"]) == ("-12.5", "12.5")
    assert (output["closing_cash"], output["free_cash"]) == (None, None)
    assert any("is below zero" in u for u in result["unresolved"])
    unsure = answer(BRIDGE, change(CASH, "flows.1.amount", {"low": "140", "high": "160"}))
    assert unsure["output"]["financing_gap"] == {"low": "0", "high": "12.5"}
    assert unsure["output"]["closing_cash"] is None
    assert any("can be below zero" in u for u in unsure["unresolved"])


def test_a_shortfall_of_free_cash_is_not_a_gap() -> None:
    output = answer(BRIDGE, {**CASH, "committed_at_end": "100"})["output"]
    assert (output["closing_cash"], output["financing_gap"]) == ("87.5", "0")
    assert (output["free_cash"], output["free_cash_shortfall"]) == ("-17.5", "17.5")


def test_sale_fees_count_once() -> None:
    gross = change(CASH, "flows.0.fees", "in_fees_paid")
    error = refused(BRIDGE, gross)
    assert (error.code, error.field) == ("INCONSISTENT", "$.flows[0].fees")
    fees = {"kind": "fees_paid", "label": "sales agents", "amount": "1", "settled_on": "2026-08-01"}
    paid = answer(BRIDGE, {**gross, "flows": [*gross["flows"], fees]})
    assert paid["output"]["closing_cash"] == "86.5"
    unknown = answer(BRIDGE, change(CASH, "flows.0.fees", "unknown"))
    assert any("fees are in the amount" in u for u in unknown["unresolved"])


@pytest.mark.parametrize("day", ["2026-06-30", "2026-10-01"])
def test_a_flow_outside_the_window_is_listed_and_not_counted(day: str) -> None:
    output = answer(BRIDGE, change(CASH, "flows.0.settled_on", day))["output"]
    assert output["closing_cash"] == "37.5"
    assert output["not_counted"][0]["why"] == "paid outside the window"
