"""The fund calculation on the issuers' own filings, against the cash flow that they report apart from it.

The gross sides come from the statement of changes in net assets. The cash comes from the cash flow statement,
which does not enter the calculation.
"""

import statistics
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
    """Nothing about the in-kind part is given, so the range is wide. It must still hold the truth.

    The reported number is cash that was paid in the window. The range is the cash side of the dealings of
    the window. The clocks differ by what was not yet settled, so this is a check of feasibility only.
    """
    widths, signs = [], 0
    for fund in FILED:
        for period, (came, left) in sides(fund).items():
            cash = facts(fund)[period].get("NetCashProvidedByUsedInFinancingActivities")
            if cash is None:
                continue
            known = {"reported_cash_net": cash, "reported_cash_basis": "settled_share_cash"}
            row = call(fund, period, came, left, **known)["products"][0]
            assert (row["same_basis"], row["reported_is_possible"]) == (False, None)
            low, high = ends(row["cash_net"])
            assert low <= cash <= high, (fund, period)
            widths.append(high - low)
            signs += low > 0 or high < 0
    assert len(widths) == 20
    assert signs == 0  # not one of these ranges says if cash came in or went out
    assert round(statistics.median(widths) / 10**6) == 3_749
    assert round(statistics.mean(widths) / 10**6) == 9_666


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


# These two numbers are not in the facts service. The reviewer read them in the filings and gave them in
# feedback/2026-12-30-fund-capability-review-0d63d40.md of the original Lab's repository.
IBIT_REDEEMED_IN_KIND = 7_529_444_375  # 10-Q for 2026-09-30, pages 3 and 5 and note 2B
EZBC_SHARES_PAYABLE = 5_050_865  # 10-Q for 2025-12-31, pages 16, 19 and 20


def test_the_whole_route_of_one_fund() -> None:
    """IBIT, January to September 2026, with both in-kind sides known: a point, not a range."""
    came, left = sides("IBIT")[NINE]
    known = facts("IBIT")[NINE]
    assert (came, left, known["StockIssued1"]) == (19_841_750_717, 16_554_942_832, 15_295_736_223)
    cash = known["NetCashProvidedByUsedInFinancingActivities"]
    out = call(
        "IBIT",
        NINE,
        came,
        left,
        in_kind=known["StockIssued1"],
        out_kind=IBIT_REDEEMED_IN_KIND,
        reported_cash_net=cash,
        reported_cash_basis="settled_share_cash",
    )
    row = out["products"][0]
    assert row["net_capital"] == "3286807885"
    assert (row["cash_creations"], row["cash_redemptions"]) == ("4546014494", "9025498457")
    assert row["cash_net"] == "-4479483963"
    # The reported number counts paid cash. The difference is named, and it is not called an error.
    assert (row["reported_less_calculated"], row["reported_is_possible"]) == ("-28437344", None)
    # On the same day the fund owed almost this amount for coins. That is another kind of debt, 721 dollars
    # smaller. The nearness is noted, not explained.
    owed = {
        f["end"]: f["value"] for f in FILED["IBIT"]["facts"] if f["concept"] == "PayableInvestmentPurchase"
    }
    assert 28_437_344 - owed["2026-09-30"] == 721


def test_the_settlement_clock_leaves_a_known_residual() -> None:
    """EZBC deals in cash. At the end of 2025 it owed 5,050,865 dollars for redeemed shares.

    It was owed 5,050,812 dollars for coins sold at the same time. That is an asset and not the debt to the
    shareholders. The filing explains the 53 dollars between them: a slippage adjustment that was still due
    when the redemption settled on 2 January 2026.
    """
    period = ("2025-04-01", "2025-12-31")
    came, left = sides("EZBC")[period]
    clock = {"receivable_change": 0, "payable_change": EZBC_SHARES_PAYABLE, "cash_fees": 0}
    out = call(
        "EZBC",
        period,
        came,
        left,
        in_kind=0,
        out_kind=0,
        reported_cash_net=facts("EZBC")[period]["NetCashProvidedByUsedInFinancingActivities"],
        reported_cash_basis="settled_share_cash",
        **clock,
    )
    row = out["products"][0]
    assert (out["cash_net"], out["cash_net_settled"]) == ("90719111", "95769976")
    assert (row["same_basis"], row["reported_less_calculated"]) == (True, "-53")
    assert row["reported_is_possible"] is False
    sold = {
        f["end"]: f["value"] for f in FILED["EZBC"]["facts"] if f["concept"] == "ReceivableInvestmentSale"
    }
    assert EZBC_SHARES_PAYABLE - sold["2025-12-31"] == 53


def test_net_capital_of_ten_funds() -> None:
    """BTCO and BTCW are left out: the facts service has only their cash flow, and that is not capital."""
    total = 0
    for fund in FILED:
        if fund in ("BTCO", "BTCW"):
            assert NINE not in sides(fund)
        elif NINE in sides(fund):
            came, left = sides(fund)[NINE]
            total += came - left
        elif fund == "ARKB":
            total += facts(fund)[NINE]["StockholdersEquityPeriodIncreaseDecrease"]
        elif fund == "EZBC":  # its year starts in April
            first = [sides(fund)[("2025-04-01", end)] for end in ("2026-03-31", "2025-12-31")]
            second = sides(fund)[("2026-04-01", "2026-09-30")]
            total += (first[0][0] - first[0][1]) - (first[1][0] - first[1][1]) + second[0] - second[1]
        else:  # MSBT started in April
            came, left = sides(fund)[("2026-04-07", "2026-09-30")]
            total += came - left
    assert total == 892_055_587
