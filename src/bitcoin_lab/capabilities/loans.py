"""Company loans against bitcoin: the balance, the pledged collateral, and the cash between two reports."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from datetime import date
from fractions import Fraction
from typing import Any

from bitcoin_lab.capabilities.fields import (
    Choice,
    Day,
    Field,
    Flag,
    Group,
    Kinds,
    ListOf,
    Moment,
    Quantity,
    Text,
    refuse,
)
from bitcoin_lab.capabilities.frame import Capability, Finding, capability
from bitcoin_lab.capabilities.numbers import ZERO, Range, exactly, total

_CURRENCY = Text("Currency code of every amount.", r"[A-Z]{3,5}")
_UNIT = Text('What 1 means, such as "dollars" or "millions of dollars".')


def _in_order(values: Mapping[str, Any]) -> tuple[date, date]:
    start, end = values["start"], values["end"]
    if end < start:
        refuse("CLOCK_MISMATCH", "$.end", "The window ends before it starts", "Give the window in order.")
    if values["observed_at"].date() < end:
        refuse(
            "CLOCK_MISMATCH",
            "$.observed_at",
            "The window had not ended yet",
            "Observe the records on or after the last day of the window.",
        )
    return start, end


# Balance and interest

DAY_COUNTS = ("actual/360", "actual/365", "actual/actual", "30/360")


def year_part(first: date, last: date, rule: str) -> Fraction:
    """The part of a year from ``first`` to ``last``, with ``last`` not included."""
    if rule == "actual/360":
        return Fraction((last - first).days, 360)
    if rule == "actual/365":
        return Fraction((last - first).days, 365)
    if rule == "30/360":
        one = min(first.day, 30)
        two = 30 if last.day == 31 and one == 30 else last.day
        months = (last.year - first.year) * 12 + last.month - first.month
        return Fraction(months * 30 + two - one, 360)
    parts, day = Fraction(0), first
    while day < last:
        turn = min(last, date(day.year + 1, 1, 1))
        parts += Fraction((turn - day).days, (date(day.year + 1, 1, 1) - date(day.year, 1, 1)).days)
        day = turn
    return parts


_LOAN_FIELDS: Mapping[str, Field] = {
    "loan": Text("Lender and facility."),
    "currency": _CURRENCY,
    "unit": _UNIT,
    "start": Day("Day of the opening balance. Interest runs from this day."),
    "end": Day("Day of the answer. Interest runs up to this day, which does not count itself."),
    "opening_principal": Quantity("Principal at the start, before the events of that day."),
    "opening_interest": Quantity("Interest that was owed and not yet paid at the start."),
    "day_count": Choice("How the contract turns days into a part of a year.", DAY_COUNTS),
    "rates": ListOf(
        "Yearly rates. The first one starts on or before the start day.",
        Group(
            "A rate from one day until the next rate.",
            {
                "from": Day("First day of this rate."),
                "yearly_rate": Quantity("0.085 is 8.5%.", 0, 10, ranged=True, unknown=True),
            },
        ),
        1,
    ),
    "events": ListOf(
        "What changed the balance, in order. A change counts from the start of its day.",
        Group(
            "One dated change.",
            {
                "kind": Choice(
                    "A draw, principal repaid, interest paid in cash, or interest added to principal.",
                    ("draw", "repay", "interest_paid", "interest_added"),
                ),
                "on": Day("Day of the change."),
                "amount": Quantity("Amount above zero.", above_zero=True),
            },
        ),
    ),
    "reported_interest": Quantity(
        "Interest expense that the company reports for this window, to compare with.", ranged=True
    ),
}


def _changed(principal: Range, owed: Range, event: Mapping[str, Any], path: str) -> tuple[Range, Range]:
    amount: Range = event["amount"]
    kind = event["kind"]
    if kind == "draw":
        return principal + amount, owed
    pool = principal if kind == "repay" else owed
    if amount.low > pool.high:
        refuse(
            "INCONSISTENT",
            f"{path}.amount",
            f"{kind} is more than what was owed on that day",
            "Check the opening balance, the rate, the day count and the order of the events.",
        )
    left = Range(max(Fraction(0), pool.low - amount.low), pool.high - amount.low)
    if kind == "repay":
        return left, owed
    return (principal + amount if kind == "interest_added" else principal), left


def _balance(values: dict[str, Any]) -> Finding:
    start, end = _in_order(values)
    rates = values["rates"]
    for i, rate in enumerate(rates):
        if (i == 0 and rate["from"] > start) or (i and rate["from"] <= rates[i - 1]["from"]):
            refuse(
                "CLOCK_MISMATCH",
                f"$.rates[{i}].from",
                "The rates do not cover the window in order",
                "Start with the rate in force on the start day, then give each later rate once.",
            )
        after = rates[i + 1]["from"] if i + 1 < len(rates) else None
        if rate["yearly_rate"] is None and rate["from"] < end and (after is None or after > start):
            refuse(
                "UNIDENTIFIED",
                f"$.rates[{i}].yearly_rate",
                "The rate is not known, so interest does not follow",
                "Give the rate, or a range that surely holds it.",
            )
    changes: dict[date, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    last = start
    for i, event in enumerate(values["events"]):
        if not last <= event["on"] <= end:
            refuse(
                "CLOCK_MISMATCH",
                f"$.events[{i}].on",
                "The event is out of order or outside the window",
                "Give the events of the window in the order they happened.",
            )
        last = event["on"]
        changes[last].append((f"$.events[{i}]", event))
    days = sorted({start, end, *changes, *(r["from"] for r in rates if start < r["from"] < end)})
    principal: Range = values["opening_principal"]
    owed: Range = values["opening_interest"]
    earned, weighted = ZERO, ZERO
    for day, following in zip(days, [*days[1:], None], strict=True):
        for path, event in changes[day]:
            principal, owed = _changed(principal, owed, event, path)
        if following is None:
            break
        rate = [r["yearly_rate"] for r in rates if r["from"] <= day][-1]
        interest = principal.times(rate).times(exactly(year_part(day, following, values["day_count"])))
        earned, owed = earned + interest, owed + interest
        weighted = weighted + principal.times(exactly((following - day).days))
    length = (end - start).days
    reported = values["reported_interest"]
    residual = None if reported is None else reported - earned
    return Finding(
        output={
            "principal": principal,
            "interest_owed": owed,
            "debt": principal + owed,
            "interest_of_window": earned,
            "average_principal": weighted.over(exactly(length)) if length else principal,
            "reported_interest": reported,
            "reported_less_calculated": residual,
        },
        scope={
            "loan": values["loan"],
            "currency": values["currency"],
            "unit": values["unit"],
            "start": start.isoformat(),
            "end": end.isoformat(),
            "day_count": values["day_count"],
        },
        assumptions=[
            "Interest is simple. It earns interest only after an interest_added event.",
            "A change counts from the start of its day.",
            "The list of events is complete.",
        ],
        unresolved=["Commitment, origination and exit fees, unless the rate includes them."],
        coverage={"days": length, "events": len(values["events"])},
        residual=residual,
    )


# Collateral

_LOT = Group(
    "Coins with one status.",
    {
        "name": Text("Which coins."),
        "btc": Quantity("Number of coins.", ranged=True),
        "status": Choice(
            "Pledged and eligible under the contract, pledged but not eligible, not pledged, or not known.",
            ("pledged_eligible", "pledged_ineligible", "unpledged", "unknown"),
        ),
        "haircut": Quantity("Part of the value that the lender ignores: 0.1 is 10%. 0 for none.", 0, 1),
        "at": Moment("When this count was true."),
    },
)
_LEVEL = Group(
    "One loan-to-value level.",
    {
        "name": Text("What the level is, such as margin call."),
        "basis": Choice(
            "The real contract, or a what-if of your own.",
            ("contract", "what_if"),
        ),
        "trigger": Choice(
            "What the contract does at this level: sets the first collateral, calls for more, sells, "
            "releases coins, or not known.",
            ("initial", "margin_call", "liquidation", "release", "unknown"),
        ),
        "conditions_met": Choice(
            "Whether everything else that the contract asks for a call is fulfilled, such as a notice.",
            ("yes", "no", "unknown"),
        ),
        "ltv": Quantity(
            "Debt over eligible collateral value: 0.75 is 75%.", above_zero=True, maximum=10, unknown=True
        ),
        "restore_to_ltv": Quantity(
            "The level that a top-up must reach.", above_zero=True, maximum=10, unknown=True
        ),
        "notice_hours": Quantity("Time that the borrower has to act.", unknown=True),
        "top_up_haircut": Quantity(
            "Part of the value of new coins that the lender ignores.", 0, 1, unknown=True
        ),
    },
)
_COLLATERAL_FIELDS: Mapping[str, Field] = {
    "loan": Text("Lender and facility."),
    "debt": Group(
        "Everything owed: principal and unpaid interest.",
        {
            "amount": Quantity("Amount owed.", above_zero=True, ranged=True),
            "currency": Text("Currency code.", r"[A-Z]{3,5}"),
            "at": Moment("When this was true."),
        },
    ),
    "mark": Group(
        "Price of one bitcoin.",
        {
            "price": Quantity("Price.", above_zero=True, ranged=True),
            "currency": Text("Currency code.", r"[A-Z]{3,5}"),
            "at": Moment("When this was true."),
        },
    ),
    "exchange_rate": Group(
        "Needed only when the two currencies differ.",
        {
            "debt_per_mark": Quantity(
                "Units of the debt's currency for one unit of the mark's currency.",
                above_zero=True,
                ranged=True,
            ),
            "at": Moment("When this was true."),
        },
    ),
    "lots": ListOf("All coins that the company owns, by status.", _LOT, 1, 200),
    "levels": ListOf("Levels to compare with. An empty list is allowed.", _LEVEL, 0, 20),
}


def _level(level: Mapping[str, Any], debt: Range, value: Range, price: Range, btc: Range) -> dict[str, Any]:
    result: dict[str, Any] = {
        "name": level["name"],
        "basis": level["basis"],
        "trigger": level["trigger"],
        "ltv": level["ltv"],
        "reached": None,
        "debt_headroom": None,
        "price_at_level": None,
        "collateral_value_to_restore": None,
        "effective_btc_to_restore": None,
        "btc_to_restore": None,
        "top_up_is_due": None,
    }
    if level["ltv"] is None:
        return result
    limit = level["ltv"]
    room = value.times(limit) - debt
    result["debt_headroom"] = room
    result["reached"] = True if room.high <= 0 else False if room.low > 0 else None
    if btc.low > 0:
        result["price_at_level"] = debt.over(limit).over(btc)
    target = level["restore_to_ltv"]
    if target is not None:
        gap = debt.over(target) - value
        extra = Range(max(Fraction(0), gap.low), max(Fraction(0), gap.high))
        result["collateral_value_to_restore"] = extra
        effective = extra.over(price)
        result["effective_btc_to_restore"] = effective
        haircut = level["top_up_haircut"]
        if haircut is not None and haircut.high < 1:
            result["btc_to_restore"] = effective.over(exactly(1) - haircut)
    if level["basis"] == "contract" and level["trigger"] == "margin_call":
        if result["reached"] is False or level["conditions_met"] == "no":
            result["top_up_is_due"] = False
        elif result["reached"] and level["conditions_met"] == "yes" and level["notice_hours"] is not None:
            result["top_up_is_due"] = True
    return result


def _price_in_debt_currency(values: Mapping[str, Any]) -> Range:
    """The mark, once every clock and currency agrees."""
    debt, mark, change = values["debt"], values["mark"], values["exchange_rate"]
    if values["observed_at"] < debt["at"]:
        refuse(
            "CLOCK_MISMATCH",
            "$.observed_at",
            "The position was observed before its own time",
            "Observe the debt, the coins and the price at or after their moment.",
        )
    clocks = {"$.mark.at": mark["at"], **{f"$.lots[{i}].at": x["at"] for i, x in enumerate(values["lots"])}}
    if change is not None:
        clocks["$.exchange_rate.at"] = change["at"]
    for path, at in clocks.items():
        if at != debt["at"]:
            refuse(
                "CLOCK_MISMATCH",
                path,
                "Not the same time as the debt",
                "Give the debt, the coins, the price and the exchange rate for one moment.",
            )
    if change is None and debt["currency"] != mark["currency"]:
        refuse(
            "UNIDENTIFIED",
            "$.exchange_rate",
            f"The debt is in {debt['currency']} and the price in {mark['currency']}",
            "Give the exchange rate for the same moment.",
        )
    price: Range = mark["price"]
    if change is not None:
        if debt["currency"] == mark["currency"] and change["debt_per_mark"] != exactly(1):
            refuse(
                "INCONSISTENT",
                "$.exchange_rate.debt_per_mark",
                "Both currencies are the same, but the exchange rate is not 1",
                "Leave the exchange rate out.",
            )
        price = price.times(change["debt_per_mark"])
    return price


def _level_notes(levels: list[dict[str, Any]]) -> list[str]:
    if not levels:
        return ["No contract level was given, so nothing says if a top-up is due."]
    unresolved = []
    for level in levels:
        if level["ltv"] is None:
            unresolved.append(f"{level['name']}: the level is not known, so nothing says if a top-up is due.")
        elif level["basis"] == "what_if":
            unresolved.append(f"{level['name']}: a what-if, not a contract. It does not make a top-up due.")
        elif level["trigger"] != "margin_call":
            unresolved.append(f"{level['name']}: not a margin call, so it says nothing about a top-up.")
        else:
            if level["conditions_met"] == "unknown":
                unresolved.append(f"{level['name']}: it is not known if the other conditions are met.")
            if level["notice_hours"] is None:
                unresolved.append(f"{level['name']}: the notice period is not known.")
        if level["restore_to_ltv"] is not None and level["top_up_haircut"] is None:
            unresolved.append(f"{level['name']}: the haircut of new coins is not known.")
    return unresolved


def _collateral(values: dict[str, Any]) -> Finding:
    debt, price = values["debt"], _price_in_debt_currency(values)
    seen: set[str] = set()
    counted: list[Range] = []
    left_out, unresolved = [], []
    for i, lot in enumerate(values["lots"]):
        if lot["name"] in seen:
            refuse("DUPLICATE", f"$.lots[{i}]", "This lot appears twice", "Give each lot once.")
        seen.add(lot["name"])
        kept: Range = lot["btc"].times(exactly(1) - lot["haircut"])
        if lot["status"] == "pledged_eligible":
            counted.append(kept)
        elif lot["status"] == "unknown":
            counted.append(Range(Fraction(0), kept.high))
            unresolved.append(f"{lot['name']}: it is not known if these coins are pledged.")
        else:
            left_out.append({"name": lot["name"], "btc": lot["btc"], "status": lot["status"]})
    btc = total(counted)
    if btc.high == 0:
        refuse(
            "UNIDENTIFIED",
            "$.lots",
            "No eligible pledged coins, so there is no loan-to-value",
            "Give the coins that are pledged for this loan. Coins that the company only owns do not count.",
        )
    value = btc.times(price)
    levels = [_level(x, debt["amount"], value, price, btc) for x in values["levels"]]
    unresolved += _level_notes(values["levels"])
    if btc.low == 0:
        unresolved.append("The pledged coins can be zero, so loan-to-value has no upper end.")
    return Finding(
        output={
            "eligible_btc_after_haircut": btc,
            "eligible_value": value,
            "ltv": debt["amount"].over(value) if btc.low > 0 else None,
            "ltv_at_least": debt["amount"].low / value.high,
            "levels": levels,
            "not_counted": left_out,
        },
        scope={
            "loan": values["loan"],
            "currency": debt["currency"],
            "at": debt["at"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        assumptions=[
            "Only pledged and eligible coins count, after their haircut.",
            "Every coin is worth the mark. A real sale of this size can bring less.",
        ],
        unresolved=unresolved,
        coverage={"lots": len(values["lots"]), "lots_counted": len(counted)},
    )


# Cash

_FLOWS: Mapping[str, tuple[int, str]] = {
    "stock_sold": (1, "Cash from selling shares."),
    "loan_drawn": (1, "Cash from a loan."),
    "bitcoin_sold": (1, "Cash from selling coins."),
    "other_in": (1, "Any other cash in."),
    "bitcoin_bought": (-1, "Cash paid for coins."),
    "shares_bought_back": (-1, "Cash paid for the company's own shares."),
    "loan_repaid": (-1, "Cash paid on principal."),
    "interest_paid": (-1, "Cash paid as interest."),
    "fees_paid": (-1, "Cash paid as fees that no other line includes."),
    "operating_costs": (-1, "Cash that the business used."),
    "other_out": (-1, "Any other cash out."),
}
_SETTLED = Day("Day when the cash moved.", unknown=True)
_SALE_FEES = Choice(
    "Where the fees of this sale are: already taken out of the amount, in a fees_paid flow, or not known.",
    ("taken_out", "in_fees_paid", "unknown"),
)
_BRIDGE_FIELDS: Mapping[str, Field] = {
    "company": Text("Name of the company."),
    "currency": _CURRENCY,
    "unit": _UNIT,
    "start": Day("Day of the opening cash, at the end of that day."),
    "end": Day("Day of the closing cash, at the end of that day."),
    "opening_cash": Quantity("Cash at the end of the start day, restricted cash included.", ranged=True),
    "restricted_at_end": Quantity("Cash at the end that the company may not use.", ranged=True, unknown=True),
    "committed_at_end": Quantity("Cash at the end that is already promised.", ranged=True, unknown=True),
    "flows": ListOf(
        "Everything that moved cash.",
        Kinds(
            "What moved the cash.",
            {
                **{
                    kind: Group(
                        about,
                        {
                            "label": Text("Which one."),
                            "amount": Quantity("Amount, not below zero.", ranged=True),
                            "settled_on": _SETTLED,
                            **({"fees": _SALE_FEES} if kind == "stock_sold" else {}),
                        },
                    )
                    for kind, (_, about) in _FLOWS.items()
                },
                "dividend": Group(
                    "A dividend. It moves cash on the payment day, not on the record day.",
                    {
                        "label": Text("Which one."),
                        "per_share": Quantity("Amount for one share, in single units of the currency."),
                        "eligible_shares": Quantity("Shares that existed on the record day.", ranged=True),
                        "units_per_amount": Quantity(
                            "How many single units of the currency make 1 here: 1000000 for millions.",
                            above_zero=True,
                        ),
                        "record_on": Day("Record day.", unknown=True),
                        "settled_on": _SETTLED,
                        "paid_in_cash": Flag("False if it is paid in shares."),
                    },
                ),
            },
        ),
    ),
    "reported_closing_cash": Quantity("Cash at the end that the company reports.", ranged=True),
}


def _sale_fees(flows: list[dict[str, Any]]) -> list[str]:
    """Fees may be taken out of a sale or stand in their own flow, never both and never nowhere."""
    paid = any(f["kind"] == "fees_paid" for f in flows)
    unresolved = []
    for i, flow in enumerate(flows):
        if flow["kind"] != "stock_sold":
            continue
        if flow["fees"] == "in_fees_paid" and not paid:
            refuse(
                "INCONSISTENT",
                f"$.flows[{i}].fees",
                "The fees of this sale are said to be in a fees_paid flow, but there is none",
                "Add the fees_paid flow, or give the amount after fees.",
            )
        if flow["fees"] == "unknown":
            unresolved.append(f"stock_sold {flow['label']}: it is not known if its fees are in the amount.")
    return unresolved


def _achievable(calculated: Range, held: list[Range | None]) -> tuple[dict[str, Any], list[str]]:
    """Cash cannot be below zero. A result below zero is a gap in the financing or in the list of flows."""
    output: dict[str, Any] = {
        "opening_plus_flows": calculated,
        "closing_cash": calculated if calculated.low >= 0 else None,
        "financing_gap": _below_zero(calculated),
        "free_cash": None,
        "free_cash_shortfall": None,
    }
    if calculated.low < 0:
        sure = "is" if calculated.high < 0 else "can be"
        return output, [
            f"The opening cash and the flows {sure} below zero, which no company can hold. A payment, a "
            "loan or a sale is missing, or a number is wrong."
        ]
    restricted, committed = held
    if restricted is None or committed is None:
        return output, ["Free cash needs the restricted and the committed cash at the end."]
    free = calculated - restricted - committed
    output |= {"free_cash": free, "free_cash_shortfall": _below_zero(free)}
    return output, []


def _below_zero(value: Range) -> Range:
    return Range(max(Fraction(0), -value.high), max(Fraction(0), -value.low))


def _bridge(values: dict[str, Any]) -> Finding:
    start, end = _in_order(values)
    lines: list[dict[str, Any]] = []
    outside, unresolved = [], _sale_fees(values["flows"])
    seen: set[tuple[str, str]] = set()
    for i, flow in enumerate(values["flows"]):
        path, day, sign = f"$.flows[{i}]", flow["settled_on"], -1
        if (flow["kind"], flow["label"]) in seen:
            refuse("DUPLICATE", path, "This flow appears twice", "Give each flow once, with its own label.")
        seen.add((flow["kind"], flow["label"]))
        if flow["kind"] == "dividend":
            if None not in (day, flow["record_on"]) and day < flow["record_on"]:
                refuse(
                    "CLOCK_MISMATCH",
                    f"{path}.settled_on",
                    "The dividend was paid before its record day",
                    "Give the record day and the payment day of the same dividend.",
                )
            amount = flow["eligible_shares"].times(flow["per_share"]).over(flow["units_per_amount"])
            if not flow["paid_in_cash"]:
                outside.append({"kind": "dividend", "label": flow["label"], "why": "not paid in cash"})
                continue
            if day is None and flow["record_on"] is not None and flow["record_on"] > end:
                day = flow["record_on"]  # Payment comes later still, so it is outside the window.
        else:
            sign, amount = _FLOWS[flow["kind"]][0], flow["amount"]
        if day is None:
            amount = Range(Fraction(0), amount.high)
            unresolved.append(f"{flow['kind']} {flow['label']}: the payment day is not known.")
        elif not start < day <= end:
            outside.append({"kind": flow["kind"], "label": flow["label"], "why": "paid outside the window"})
            continue
        lines.append(
            {"kind": flow["kind"], "label": flow["label"], "cash": amount.times(exactly(sign))},
        )
    change = total(x["cash"] for x in lines)
    closing = values["opening_cash"] + change
    held, notes = _achievable(closing, [values["restricted_at_end"], values["committed_at_end"]])
    unresolved += notes
    reported = values["reported_closing_cash"]
    residual = None if reported is None else reported - closing
    kinds = sorted({x["kind"] for x in lines})
    return Finding(
        output={
            "cash_change": change,
            **held,
            "by_kind": {k: total(x["cash"] for x in lines if x["kind"] == k) for k in kinds},
            "not_counted": outside,
            "reported_closing_cash": reported,
            "reported_less_calculated": residual,
        },
        scope={
            "company": values["company"],
            "currency": values["currency"],
            "unit": values["unit"],
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
        assumptions=[
            "A flow counts if its cash moved after the start day and up to the end day.",
            "The list of flows is complete. The residual holds everything that is missing.",
        ],
        unresolved=unresolved,
        coverage={"flows_counted": len(lines), "flows_not_counted": len(outside)},
        residual=residual,
    )


CAPABILITIES: tuple[Capability, ...] = (
    capability(
        "loan_balance",
        validation="exact_accounting",
        about="Principal and interest of one loan from its dated draws, payments and rates.",
        never="It does not say what the lender will demand, and it is not a forecast of the rate.",
        fields=_LOAN_FIELDS,
        optional=("reported_interest",),
        work=_balance,
    ),
    capability(
        "collateral_position",
        validation="exact_accounting",
        about="Loan-to-value from the pledged coins at one moment, and the distance to each level.",
        never="It does not predict a sale. It says that a top-up is due only for a margin call of the real "
        "contract whose conditions and notice period are given.",
        fields=_COLLATERAL_FIELDS,
        optional=("exchange_rate",),
        work=_collateral,
        version=2,
    ),
    capability(
        "cash_bridge",
        validation="exact_accounting",
        about="Cash at the end of a window from the cash at its start and each dated payment.",
        never="It does not explain the residual, and restricted or promised cash is not free cash.",
        fields=_BRIDGE_FIELDS,
        optional=("reported_closing_cash",),
        work=_bridge,
        version=2,
    ),
)
