"""The loan calculations on what companies filed: stated interest, pledged coins, and one company's cash."""

import itertools
import statistics
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

import pytest
from helpers import CLOCKS, answer, ends, number, records

FILED = records("loan_records.json")
CHECKS = records("loan_checks.json")
PLEDGES = FILED["collateral"]


@pytest.mark.parametrize("row", FILED["interest"], ids=lambda r: r["company"])
def test_interest_that_a_company_states_for_one_loan(row: dict[str, Any]) -> None:
    def interest(rule: str, last_day_counts: bool) -> Fraction:
        end = date.fromisoformat(row["through"]) + timedelta(days=last_day_counts)
        call = {
            "loan": row["loan"],
            "currency": "USD",
            "unit": "dollars",
            "start": row["from"],
            "end": end.isoformat(),
            "opening_principal": row["principal"],
            "opening_interest": "0",
            "day_count": rule,
            "rates": [{"from": row["from"], "yearly_rate": row["yearly_rate"]}],
            "events": [],
            "reported_interest": row["interest"],
            **CLOCKS,
        }
        return number(answer("loan_balance", call)["output"]["reported_less_calculated"])

    half = Fraction(row["step"]) / 2
    assert abs(interest("actual/365", True)) <= half
    assert abs(interest("actual/365", False)) > half  # The filing counts the draw day and the last day.
    if row["company"] == "KULR":  # Semler rounds to $1,000, which does not tell the two rules apart.
        assert abs(interest("actual/360", True)) > half


def position(row: dict[str, Any], coins: str, price: str) -> dict[str, Any]:
    at = f"{row['at']}T23:59:59Z"
    call = {
        "loan": row["company"],
        "debt": {"amount": row["principal"], "currency": "USD", "at": at},
        "mark": {"price": price, "currency": "USD", "at": at},
        "lots": [{"name": "pledged", "btc": coins, "status": "pledged_eligible", "haircut": "0", "at": at}],
        "levels": [],
        **CLOCKS,
        "observed_at": at,
    }
    return dict(answer("collateral_position", call)["output"])


def reported_ltv(row: dict[str, Any]) -> Fraction:
    return Fraction(row["principal"]) / Fraction(row["fair_value"])


def points(rows: list[dict[str, Any]], coins: str) -> float:
    """Mean absolute error of loan-to-value in percentage points, at a price from another source."""
    found = [
        number(position(r, r[coins], CHECKS["prices"]["usd"][r["at"]])["ltv"]) - reported_ltv(r) for r in rows
    ]
    return round(float(100 * statistics.mean(abs(x) for x in found)), 3)


def test_pledged_coins_at_an_independent_price_give_the_reported_ltv() -> None:
    assert (len(PLEDGES), len({r["company"] for r in PLEDGES})) == (9, 6)
    assert points(PLEDGES, "pledged_btc") == 0.031


def test_all_owned_coins_would_give_a_wrong_ltv() -> None:
    rows = [r for r in PLEDGES if "owned_btc" in r]
    assert len(rows) == 4
    assert points(rows, "owned_btc") == 35.02
    assert points(rows, "pledged_btc") < 0.04


def test_the_ltv_at_the_start_of_the_loan_goes_stale() -> None:
    rows = [r for r in PLEDGES if "start_ltv" in r]
    assert [round(float(100 * (Fraction(r["start_ltv"]) - reported_ltv(r))), 2) for r in rows] == [8.33, 3.55]


def test_the_one_ltv_that_a_company_states() -> None:
    (row,) = (r for r in PLEDGES if "stated_ltv" in r)
    ltv = number(position(row, row["pledged_btc"], CHECKS["prices"]["usd"][row["at"]])["ltv"])
    assert abs(ltv - Fraction(row["stated_ltv"])) < Fraction(1, 2000)


# Strive's cash

KINDS = {
    "CashAcquiredFromAcquisition": "other_in",
    "PaymentForAcquisitionCryptoAsset": "bitcoin_bought",
    "PaymentsOfDividendsPreferredStockAndPreferenceStock": "other_out",
    "PaymentsOfStockIssuanceCosts": "fees_paid",
    "PaymentsRelatedToTaxWithholdingForShareBasedCompensation": "other_out",
    "PaymentsToAcquireEquitySecuritiesFvNi": "other_out",
    "ProceedsFromIssuanceOfCommonStock": "stock_sold",
    "ProceedsFromIssuanceOfPreferredStockAndPreferenceStock": "stock_sold",
    "ProceedsFromWarrantExercises": "stock_sold",
    "RepaymentsOfConvertibleDebt": "loan_repaid",
    "RepaymentsOfNotesPayable": "loan_repaid",
}
CASH, OPERATIONS = "CashAndCashEquivalentsAtCarryingValue", "NetCashProvidedByUsedInOperatingActivities"


def strive(concept: str, end: str) -> int:
    return next((x["value"] for x in CHECKS["strive"] if (x["concept"], x["end"]) == (concept, end)), 0)


def bridge(start: str, end: str, flows: list[dict[str, Any]], **more: Any) -> dict[str, Any]:
    call = {
        "company": "Strive",
        "currency": "USD",
        "unit": "dollars",
        "start": start,
        "end": end,
        "opening_cash": str(strive(CASH, start)),
        "restricted_at_end": None,
        "committed_at_end": None,
        "flows": flows,
        **CLOCKS,
        "available_at": "2026-11-06T22:00:00Z",
        **more,
    }
    return dict(answer("cash_bridge", call)["output"])


@pytest.mark.parametrize(
    ("end", "residual", "change"),
    [("2026-03-31", 479000, 27593000), ("2026-06-30", 2173000, 77967000), ("2026-09-30", 3688000, 217906000)],
)
def test_the_cash_of_one_company(end: str, residual: int, change: int) -> None:
    # The filing gives totals for the window, not payment days. The last day stands for "inside the window".
    flows = [
        {"kind": kind, "label": concept, "amount": str(strive(concept, end)), "settled_on": end}
        for concept, kind in KINDS.items()
    ]
    used = str(-strive(OPERATIONS, end))
    flows.append({"kind": "operating_costs", "label": "operations", "amount": used, "settled_on": end})
    output = bridge("2025-12-31", end, flows, reported_closing_cash=str(strive(CASH, end)))
    assert strive(CASH, end) - strive(CASH, "2025-12-31") == change
    assert number(output["reported_less_calculated"]) == residual
    assert output["free_cash"] is None


def test_daily_dividends_on_the_payment_clock() -> None:
    """Rate and share counts from the weekly notices, against the cash flow statement of the quarter."""
    declared = FILED["dividends"]
    counts = [(date.fromisoformat(x["at"]), x["count"].replace(",", "")) for x in declared["shares"]]
    closed = {date.fromisoformat(x) for x in declared["holidays"]}
    window = [date(2026, 6, 30) + timedelta(days=n) for n in range(93)]
    open_days = [d for d in window if d.weekday() < 5 and d not in closed]
    rates = {m["month"]: m for m in declared["months"]}
    for month, terms in rates.items():
        assert sum(d.isoformat().startswith(month) for d in open_days) == terms["days"]
    flows = []
    for record, paid in itertools.pairwise(open_days):
        before = max(x for x in counts if x[0] <= record)[1]
        after = min(x for x in counts if x[0] >= record)[1]
        flows.append(
            {
                "kind": "dividend",
                "label": paid.isoformat(),
                "per_share": rates[paid.isoformat()[:7]]["per_share"],
                "eligible_shares": {"low": before, "high": after},
                "units_per_amount": "1",
                "record_on": record.isoformat(),
                "settled_on": paid.isoformat(),
                "paid_in_cash": True,
            }
        )
    low, high = (-x for x in reversed(ends(bridge("2026-06-30", "2026-09-30", flows)["cash_change"])))
    concept = "PaymentsOfDividendsPreferredStockAndPreferenceStock"
    paid_in_quarter = strive(concept, "2026-09-30") - strive(concept, "2026-06-30")
    assert (len(flows), paid_in_quarter) == (64, 28701000)
    assert (round(low), round(high)) == (28545601, 29502629)
    assert low < paid_in_quarter < high
    # The last share count for the whole quarter, without the record days, is 47% too high.
    quarter = sum(Fraction(m["per_share"]) * m["days"] for m in rates.values())
    assert round(float(quarter * Fraction(counts[-1][1]) / paid_in_quarter), 2) == 1.47
