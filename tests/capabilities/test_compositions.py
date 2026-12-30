"""Calculations that feed each other, on real records. Nothing in the middle is filled in by hand."""

import itertools
from datetime import date, timedelta
from fractions import Fraction
from typing import Any

import pytest
from helpers import CLOCKS, answer, ends, number, records
from morpho_records import SCOPE, history, steps

from bitcoin_lab.capabilities.morpho_math import interest_on
from bitcoin_lab.domain.errors import LabError

Json = dict[str, Any]
LEARN = 6
TOTALS = ("supply_assets", "supply_shares", "borrow_assets", "borrow_shares", "fee")

# Ledger, use of the market, hidden rate, interest, next ledger


def run(name: str, past: Json, anchor: Json, events: list[Json], to_block: int) -> Json:
    window = {**past["history"], "from_block": anchor["block"] + 1, "to_block": to_block}
    call = {k: past[k] for k in SCOPE} | {"anchor": anchor, "history": window, "events": events}
    return dict(answer(name, call)["output"])


def on_its_own(market: str, learn: int, nudge: Fraction = Fraction(1)) -> tuple[Json, int]:
    """Follow a market to its end without its interest.

    The ledger learns the hidden rate from the first accruals. After that it gets only what users did, and
    when. Each interest is calculated and becomes an event of the next ledger.
    """
    past = history(market)
    scope = {k: past[k] for k in SCOPE}
    # The stored rate at target is taken out: only the accruals may show it.
    anchor = {k: v for k, v in past["anchor"].items() if k not in {"rate_at_target", "positions"}}
    places = [i for i, event in enumerate(past["events"]) if event["kind"] == "accrue"]
    ledger = run("morpho_replay", past, anchor, past["events"][: places[learn]], past["history"]["to_block"])
    windows = {"windows": ledger["last_windows"], "cutoff_time": int(ledger["time"])}
    found = answer("morpho_rate_at_target", {**scope, **windows})["output"]
    rate = str(round(int(found["rate_at_target"]) * nudge))
    added = 0
    for here, following in itertools.pairwise([*places[learn:], len(past["events"])]):
        real = past["events"][here]
        when = {k: real[k] for k in ("block", "log", "time")}
        state = {"time": int(ledger["time"]), **{k: ledger[k] for k in TOTALS}}
        step = {"state": state, "rate_at_target": rate, "rate_time": state["time"], "to_time": when["time"]}
        after = answer("morpho_accrue", {**scope, **step})["output"]
        seen = {"rate": after["borrow_rate"], **{k: after[k] for k in ("interest", "fee_shares")}}
        rate, added = after["rate_at_target"], added + int(after["interest"])
        # The block of an accrual can hold earlier events, so the ledger starts one block before it.
        start = {"block": when["block"] - 1, **state}
        flows = past["events"][here + 1 : following]
        last = flows[-1]["block"] if flows else when["block"]
        ledger = run("morpho_replay", past, start, [{"kind": "accrue", **when, **seen}, *flows], last)
    return {**ledger, "rate_at_target": rate}, added


@pytest.mark.parametrize(
    ("market", "accruals", "rival_error"),
    [("cbBTC/USDC", 482, -0.412), ("WBTC/USDC", 320, -0.398), ("FXRP/RLUSD", 119, -0.025)],
)
def test_a_ledger_that_calculates_all_later_interest_itself(
    market: str, accruals: int, rival_error: float
) -> None:
    """The end state agrees with a second node to the last unit. The rival keeps the last rate it saw."""
    end, added = on_its_own(market, LEARN)
    read = history(market)["terminal"]
    names = (*TOTALS, "rate_at_target")
    assert {k: end[k] for k in names} == {k: read[k] for k in names}
    later = steps(market)[LEARN:]
    truth = sum(step.interest for step in later)
    assert (len(later), added) == (accruals, truth)
    kept = steps(market)[LEARN - 1].rate
    rival = sum(interest_on(s.borrow_assets, kept, s.to_time - s.from_time) for s in later)
    assert float(Fraction(rival, truth) - 1) == pytest.approx(rival_error, abs=0.001)


def test_a_hidden_rate_that_is_a_little_wrong_is_refused() -> None:
    """One part in a million is enough: the next loan no longer fits the calculated totals."""
    with pytest.raises(LabError) as error:
        on_its_own("FXRP/RLUSD", LEARN, Fraction(10**6 + 1, 10**6))
    assert error.value.code == "INCONSISTENT"


# A company loan: reported interest, hidden date, debt, pledged coins, cash

LOAN = records("loan_records.json")["margin"]
CHECKS = records("loan_checks.json")
TERMS = {row["what"].split(",")[0]: row["value"] for row in LOAN["terms"]}
RULES = ("actual/360", "actual/365", "actual/actual", "30/360")


def loan(start: str, end: str, principal: str, rule: str, events: list[Json], **more: Any) -> Json:
    call = {
        "loan": LOAN["loan"],
        "currency": "USD",
        "unit": "dollars",
        "start": start,
        "end": end,
        "opening_principal": principal,
        "opening_interest": "0",
        "day_count": rule,
        "rates": [{"from": start, "yearly_rate": TERMS["yearly rate"]}],
        "events": events,
        **CLOCKS,
        **more,
    }
    return dict(answer("loan_balance", call)["output"])


def dates_that_fit(row: Json, principal: str) -> list[tuple[str, str, str]]:
    """Each day count, date and closing principal that gives the reported interest to the dollar."""
    first, last = date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
    fit = []
    for rule, n in itertools.product(RULES, range((last - first).days)):
        on = (first + timedelta(days=n)).isoformat()
        event = {"kind": row["change"], "on": on, "amount": row["amount"]}
        out = loan(row["start"], row["end"], principal, rule, [event], reported_interest=row["interest"])
        if abs(number(out["reported_less_calculated"])) <= Fraction(1, 2):
            fit.append((rule, on, out["principal"]))
    return fit


def ltv(name: str) -> str:
    """The contract states the value of the coins in percent of the debt. This is the inverse."""
    return decimal(100 / Fraction(TERMS[name]))


def decimal(value: Fraction) -> str:
    whole = round(value * 10**60)
    return f"{whole // 10**60}.{whole % 10**60:060}"


def level(name: str, trigger: str) -> Json:
    return {
        "name": name,
        "basis": "contract",
        "trigger": trigger,
        "conditions_met": "unknown",
        "ltv": ltv(name),
        "restore_to_ltv": ltv("restore"),
        "notice_hours": None,  # The filing gives no time for a call.
        "top_up_haircut": "0",
    }


def levels(debt: Any, price: str, coins: str, on: str) -> dict[str, Json]:
    at = f"{on}T12:00:00Z"
    call = {
        "loan": LOAN["loan"],
        "debt": {"amount": debt, "currency": "USD", "at": at},
        "mark": {"price": price, "currency": "USD", "at": at},
        "lots": [{"name": "pledged", "btc": coins, "status": "pledged_eligible", "haircut": "0", "at": at}],
        "levels": [level("call", "margin_call"), level("release", "release"), level("restore", "initial")],
        **CLOCKS,
        "observed_at": at,
    }
    return {row["name"]: row for row in answer("collateral_position", call)["output"]["levels"]}


def coins_moved(row: Json, price: str) -> Fraction:
    """The coins that bring the loan back to its target at this price."""
    found = levels(row["principal"], price, row["coins_before"], row["on"])
    if row["kind"] == "call":
        return number(found["call"]["btc_to_restore"])
    return number(found["restore"]["debt_headroom"]) / Fraction(ltv("restore")) / number(price)


def price_at(row: Json, debt: Any) -> tuple[Fraction, Fraction]:
    return ends(levels(debt, "70000", row["coins_before"], row["on"])[row["kind"]]["price_at_level"])


def first_reached(kind: str, price: Fraction) -> str:
    sign = -1 if kind == "call" else 1
    rows = CHECKS["hours"][kind]["new_extremes"]
    hour = next(row["hour"] for row in rows if sign * number(row["price"]) >= sign * price)
    return str(hour)


def test_reported_interest_shows_the_hidden_dates_of_a_loan() -> None:
    """The reports give the interest of a quarter, but not the day of the draw or the payment.

    One day count and one date fit in each quarter. The debt after the first is the start of the second.
    """
    second, third = LOAN["interest"]
    ((rule, on, principal),) = dates_that_fit(second, second["opening_principal"])
    assert (rule, on, number(principal)) == ("actual/360", "2026-04-04", 55_000_000)
    assert number(principal) == number(third["opening_principal"])
    ((rule, on, principal),) = dates_that_fit(third, principal)
    assert (rule, on, number(principal)) == ("actual/360", "2026-07-16", 35_000_000)


def test_contract_levels_give_the_coins_that_moved() -> None:
    """The levels, the debt and the coins before each move were public before it."""
    call, release = LOAN["moves"]
    found, rival = [], []
    for row in (call, release):
        assert row["known_since"] < row["on"]
        low, high = price_at(row, row["principal"])
        assert low == high
        found.append(coins_moved(row, decimal(low)))
        rival.append(coins_moved(row, CHECKS["prices"]["usd"][row["on"]]))
    assert [round(float(x), 1) for x in found] == [185.7, 189.0]
    assert [round(x) for x in found] == [int(call["coins_moved"]), int(release["coins_moved"])]
    # The same contract, but at the closing price of the day.
    assert [round(float(x), 1) for x in rival] == [141.4, 178.5]


def test_when_the_price_reached_the_levels() -> None:
    """The unpaid interest is not reported, so the debt is a range: none, or 31 days of it.

    The call fits its reported day in New York. The release was reported one day after its level was reached.
    """
    reached = {}
    for row in LOAN["moves"]:
        month_ago = (date.fromisoformat(row["on"]) - timedelta(days=31)).isoformat()
        owed = loan(month_ago, row["on"], row["principal"], "actual/360", [])["debt"]
        prices = price_at(row, {"low": row["principal"], "high": owed})
        reached[row["kind"]] = [(round(p), first_reached(row["kind"], p)) for p in prices]
    assert reached == {
        "call": [(62_195, "2026-06-04T01"), (62_597, "2026-06-04T01")],  # June 3, 21:00 in New York
        "release": [(79_612, "2026-08-24T14"), (80_126, "2026-08-25T02")],  # August 24, 10:00 and 22:00
    }


def test_the_coins_and_the_cash_behind_the_loan() -> None:
    """What the company could still give, with the unknowns left open."""
    call, _ = LOAN["moves"]
    owned = LOAN["coins_owned"]
    all_pledged = levels(call["principal"], "70000", owned["count"], owned["at"])
    assert round(number(all_pledged["restore"]["price_at_level"])) == 32_841
    at_call = levels(call["principal"], "62000", call["coins_before"], call["on"])["call"]
    assert (at_call["reached"], at_call["top_up_is_due"]) == (True, None)

    cash = LOAN["cash"]
    opening = Fraction(LOAN["interest"][-1]["opening_principal"]) - Fraction(LOAN["interest"][-1]["amount"])
    drawn, repaid = LOAN["drawn_in_nine_months"], LOAN["repaid_in_nine_months"]
    before = str(int(opening) - int(drawn) + int(repaid))
    events = [
        {"kind": "draw", "on": "2026-04-04", "amount": drawn},
        {"kind": "repay", "on": "2026-07-16", "amount": repaid},
    ]
    # The dates play no part here, only the totals of the nine months.
    after = loan("2025-12-31", "2026-10-01", before, "actual/360", events)
    assert (before, number(after["principal"])) == ("50000000", 35_000_000)
    facility = [("loan_drawn", "credit facility", drawn), ("loan_repaid", "credit facility", repaid)]
    named = [(row["kind"], row["label"], row["amount"]) for row in LOAN["flows"]]
    flows = [
        {"kind": kind, "label": label, "amount": amount, "settled_on": cash["end"]}
        | ({"fees": "taken_out"} if kind == "stock_sold" else {})
        for kind, label, amount in named + facility
    ]
    bridge = {
        "company": LOAN["company"],
        "currency": "USD",
        "unit": "dollars",
        "start": cash["start"],
        "end": cash["end"],
        "opening_cash": cash["opening"],
        "restricted_at_end": cash["restricted"],
        "committed_at_end": None,
        "flows": flows,
        "reported_closing_cash": cash["closing"],
        **CLOCKS,
    }
    unknown = answer("cash_bridge", bridge)["output"]
    assert number(unknown["reported_less_calculated"]) == 0  # Their statement balances, so this is no test.
    assert unknown["free_cash"] is None
    # They owe this only if they close the purchase of a property, so it is none or all of it.
    promised = {"low": "0", "high": cash["promised_on_closing"]}
    known = answer("cash_bridge", bridge | {"committed_at_end": promised})["output"]
    assert ends(known["free_cash"]) == (15_952_383, 78_052_383)


# Funds: the route of the shares, the cash, and the coins that the cash had to buy or sell

FUNDS = {row["product"]: row for row in records("funds_filings_2026.json")["funds"]}
ROUTES = {name for name, row in FUNDS.items() if row["creations_in_kind"] is not None}


def route(names: set[str], shown: set[str]) -> Json:
    """The cash of these funds, if only some of them had shown their coins in kind."""
    products = [
        {
            "issuer": name,
            "product": name,
            "share_class": "fund ordinary",
            "gross_basis": "reported_gross",
            **{
                side: {"total": row[side], "in_kind": row[f"{side}_in_kind"] if name in shown else None}
                for side in ("creations", "redemptions")
            },
        }
        for name, row in FUNDS.items()
        if name in names
    ]
    call = {
        "currency": "USD",
        "unit": "dollars",
        "valuation": "issuer reported period transaction values",
        "period_start": "2026-01-01",
        "period_end": "2026-09-30",
        "products": products,
        **CLOCKS,
    }
    return dict(answer("fund_cash_route", call)["output"])


def test_the_cash_of_a_fund_against_its_coin_trades() -> None:
    """The route gives the cash, and the cash has to become coins. Three funds stay open."""
    left, open_ranges = {}, {}
    for name, row in FUNDS.items():
        low, high = ends(route({name}, ROUTES)["cash_net"])
        if name in ROUTES:
            assert low == high
            left[name] = int(low) - row["coin_net"]
        else:
            assert row["coin_net"] is None
            open_ranges[name] = (int(low), int(high))
    assert left == {
        "ARKB": 0,
        "BITB": 131_000,
        "BTCO": 0,
        "BTCW": 0,
        "EZBC": 5_676_188,
        "FBTC": -58_998_000,
        "HODL": 184_127,
        "IBIT": 136_117_188,
        "MSBT": 0,
    }
    assert open_ranges == {
        "BRRR": (-65_828_333, 67_404_422),
        "BTC": (-310_456_000, 1_326_995_000),
        "GBTC": (-2_982_639_000, 303_567_000),
    }


def test_which_routes_must_be_known_to_know_the_direction_of_the_cash() -> None:
    """Twelve funds had more creations than redemptions, but cash left them."""
    everyone = set(FUNDS)
    truth = ends(route(everyone, ROUTES)["cash_net"])
    assert truth == (-8_888_297_986, -3_831_408_231)
    decided = []
    for count in range(4):
        for shown in itertools.combinations(sorted(ROUTES), count):
            low, high = ends(route(everyone, set(shown))["cash_net"])
            assert low <= truth[0] <= truth[1] <= high
            if high < 0 or low > 0:
                decided.append((*shown, int(low), int(high)))
    assert decided == [
        ("ARKB", "FBTC", "IBIT", -10_847_763_208, -1_614_080_055),
        ("BITB", "FBTC", "IBIT", -12_232_219_208, -312_104_055),
    ]
