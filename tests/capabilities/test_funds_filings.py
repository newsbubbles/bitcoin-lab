"""The fund calculation on the issuers' own filings, against the cash flow that they report apart from it.

The gross sides come from the statement of changes in net assets. The cash comes from the cash flow statement,
which does not enter the calculation.
"""

from fractions import Fraction
from typing import Any

from helpers import CLOCKS, answer, ends, records

FILED = records("funds_sec_facts.json")["funds"]
SIDES = {
    "creations": (
        "PartnersCapitalAccountSaleOfUnits",
        "TemporaryEquityStockIssuedDuringPeriodValueNewIssues",
        "StockIssuedDuringPeriodValueNewIssues",
    ),
    "redemptions": (
        "PartnersCapitalAccountRedemptions",
        "StockRedeemedOrCalledDuringPeriodValue",
        "StockRepurchasedDuringPeriodValue",
    ),
}
HALF, NINE = ("2026-01-01", "2026-06-30"), ("2026-01-01", "2026-09-30")
QUARTERS = [("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")]


def facts(fund: str) -> dict[tuple[str, str], dict[str, int]]:
    periods: dict[tuple[str, str], dict[str, int]] = {}
    for fact in FILED[fund]["facts"]:
        if fact["start"]:
            periods.setdefault((fact["start"], fact["end"]), {})[fact["concept"]] = fact["value"]
    return periods


def sides(fund: str) -> dict[tuple[str, str], tuple[int, int]]:
    """Gross creations and redemptions for each period where the filings give both."""
    found = {}
    for period, known in facts(fund).items():
        came, left = (next((known[c] for c in names if c in known), None) for names in SIDES.values())
        net = known.get("TemporaryEquityIssuePeriodIncreaseOrDecrease")
        if left is None and came is not None and net is not None:
            left = came - net
        if came is not None and left is not None:
            found[period] = (came, left)
    for period, count in ((HALF, 2), (NINE, 3)):
        parts = [found.get(q) for q in QUARTERS[:count]]
        if period not in found and None not in parts:
            found[period] = (sum(p[0] for p in parts if p), sum(p[1] for p in parts if p))
    return found


def call(fund: str, period: tuple[str, str], came: int, left: int, **known: Any) -> dict[str, Any]:
    product = {
        "issuer": fund,
        "product": fund,
        "share_class": "only one",
        "gross_basis": "reported_gross",
        "creations": {"total": came, "in_kind": known.get("in_kind")},
        "redemptions": {"total": left, "in_kind": known.get("out_kind")},
        **{k: v for k, v in known.items() if k not in ("in_kind", "out_kind")},
    }
    arguments = {
        **CLOCKS,
        "source": "company facts of the US Securities and Exchange Commission",
        "currency": "USD",
        "unit": "dollars",
        "valuation": "as in the filing",
        "period_start": period[0],
        "period_end": period[1],
        "products": [product],
    }
    return dict(answer("fund_cash_route", arguments)["output"])


def test_the_reported_cash_lies_in_the_range() -> None:
    """Nothing about the in-kind part is given, so the range is wide. It must still hold the truth."""
    checked = 0
    for fund in FILED:
        for period, (came, left) in sides(fund).items():
            cash = facts(fund)[period].get("NetCashProvidedByUsedInFinancingActivities")
            if cash is None:
                continue
            row = call(fund, period, came, left, reported_cash_net=cash)["products"][0]
            assert row["reported_is_possible"] is True, (fund, period)
            checked += 1
    assert checked == 20


def test_known_in_kind_creations_give_the_reported_cash() -> None:
    """IBIT reports creations in kind and creations in cash in different places."""
    gaps = {}
    for period, (came, left) in sides("IBIT").items():
        known = facts("IBIT")[period]
        if "ProceedsFromOtherEquity" in known:
            row = call("IBIT", period, came, left, in_kind=known["StockIssued1"])["products"][0]
            low, high = ends(row["cash_creations"])
            assert low == high
            gaps[period] = int(low - Fraction(known["ProceedsFromOtherEquity"]))
    assert gaps == {
        ("2025-01-01", "2025-12-31"): 0,
        ("2026-01-01", "2026-03-31"): 0,
        ("2026-01-01", "2026-06-30"): 989,
        ("2026-01-01", "2026-09-30"): 28_437_344,
    }
    # The last gap is cash not yet settled: the fund owed almost the same amount for coins just bought.
    owed = [f for f in FILED["IBIT"]["facts"] if f["concept"] == "PayableInvestmentPurchase"]
    assert {f["end"]: f["value"] for f in owed}["2026-09-30"] == 28_436_623


def test_the_settlement_clock_closes_a_real_gap() -> None:
    """EZBC deals in cash. At the end of 2025 it still owed 5,050,812 dollars for redeemed shares."""
    period = ("2025-04-01", "2025-12-31")
    came, left = sides("EZBC")[period]
    cash = facts("EZBC")[period]["NetCashProvidedByUsedInFinancingActivities"]
    owed = {
        f["end"]: f["value"] for f in FILED["EZBC"]["facts"] if f["concept"] == "ReceivableInvestmentSale"
    }
    clock = {"receivable_change": 0, "payable_change": owed["2025-12-31"], "cash_fees": 0}
    out = call("EZBC", period, came, left, in_kind=0, out_kind=0, reported_cash_net=cash, **clock)
    assert out["cash_net"] == str(came - left) != str(cash)
    assert out["cash_net_settled"] == str(cash)
    assert out["products"][0]["reported_less_calculated"] == "0"


def test_net_capital_of_twelve_funds() -> None:
    """The research gave +864.251 million dollars for January to September 2026. This route gives 870.141."""
    total = 0
    for fund in FILED:
        known = facts(fund)
        if NINE in sides(fund):
            came, left = sides(fund)[NINE]
            total += came - left
        elif fund == "ARKB":
            total += known[NINE]["StockholdersEquityPeriodIncreaseDecrease"]
        elif fund == "EZBC":  # its year starts in April
            first = [sides(fund)[("2025-04-01", end)] for end in ("2026-03-31", "2025-12-31")]
            second = sides(fund)[("2026-04-01", "2026-09-30")]
            total += (first[0][0] - first[0][1]) - (first[1][0] - first[1][1]) + second[0] - second[1]
        elif fund == "MSBT":  # it started in April
            came, left = sides(fund)[("2026-04-07", "2026-09-30")]
            total += came - left
        else:  # BTCO and BTCW: only the cash flow is in the facts service
            total += known[NINE]["NetCashProvidedByUsedInFinancingActivities"]
    assert total == 870_141_124
