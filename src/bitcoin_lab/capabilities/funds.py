"""How much of a fund's creations and redemptions moved as cash, and how much as coins."""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from typing import Any

from bitcoin_lab.capabilities.fields import Choice, Day, Field, Group, ListOf, Quantity, Text, refuse
from bitcoin_lab.capabilities.frame import Capability, Finding, capability
from bitcoin_lab.capabilities.numbers import Range, total

_SIDE = {
    "total": Quantity("Gross amount of this side in the declared currency.", ranged=True, unknown=True),
    "in_kind": Quantity("Part of this side that settled in coins.", ranged=True, unknown=True),
}
_PRODUCT = Group(
    "One share class of one product.",
    {
        "issuer": Text("Issuer name."),
        "product": Text("Product name or ticker."),
        "share_class": Text("Share class."),
        "gross_basis": Choice(
            "Where the gross totals come from: reported gross sides, or shares times net asset value.",
            ("reported_gross", "shares_times_nav"),
        ),
        "creations": Group("Capital that came in.", _SIDE),
        "redemptions": Group("Capital that went out.", _SIDE),
        "receivable_change": Quantity(
            "Rise in cash still owed to the fund for shares already sold.", None, ranged=True, unknown=True
        ),
        "payable_change": Quantity(
            "Rise in cash that the fund still owes for shares already redeemed.",
            None,
            ranged=True,
            unknown=True,
        ),
        "cash_fees": Quantity("Creation and redemption fees that the fund received in cash.", ranged=True),
        "reported_cash_net": Quantity(
            "Net cash from share dealing that the issuer reports separately, to compare with.",
            None,
            ranged=True,
        ),
    },
    frozenset({"receivable_change", "payable_change", "cash_fees", "reported_cash_net"}),
)
_FIELDS: Mapping[str, Field] = {
    "currency": Text("Currency code of every amount.", r"[A-Z]{3,5}"),
    "unit": Text('What 1 means, such as "dollars" or "millions of dollars".'),
    "valuation": Text("How the coins were valued, and at which time."),
    "period_start": Day("First day of the report window."),
    "period_end": Day("Last day of the report window."),
    "products": ListOf("The products to count. Each one appears once.", _PRODUCT, 1, 100),
}


def _cash_part(side: Mapping[str, Range | None], path: str) -> Range:
    """Cash = total less in kind. Both ends keep in kind between zero and the total."""
    gross, in_kind = side["total"], side["in_kind"]
    if gross is None:
        refuse(
            "UNIDENTIFIED",
            f"{path}.total",
            "The gross total is not known, so no range for the cash part follows",
            "Give the gross creations and the gross redemptions. A net number cannot replace them.",
        )
    if in_kind is None:
        return Range(Fraction(0), gross.high)
    if in_kind.low > gross.high:
        refuse(
            "INCONSISTENT",
            f"{path}.in_kind",
            "More settled in kind than the side's gross total",
            "Check the units, the valuation and the window of both numbers.",
        )
    return Range(max(Fraction(0), gross.low - in_kind.high), gross.high - in_kind.low)


def _one(product: Mapping[str, Any], path: str) -> tuple[dict[str, Any], list[str]]:
    came, left = product["creations"], product["redemptions"]
    cash_in, cash_out = _cash_part(came, f"{path}.creations"), _cash_part(left, f"{path}.redemptions")
    cash = cash_in - cash_out
    name = f"{product['issuer']} {product['product']} {product['share_class']}"
    open_points = [
        f"{name}: the in-kind part of {side} is not known, so its cash part can be anything up to the total."
        for side in ("creations", "redemptions")
        if product[side]["in_kind"] is None
    ]
    settled = None
    clock = [product[k] for k in ("receivable_change", "payable_change", "cash_fees")]
    if None in clock:
        open_points.append(
            f"{name}: cash on the settlement clock needs the change in receivable, in payable, and the fees."
        )
    else:
        settled = cash - clock[0] + clock[1] + clock[2]
    if product["gross_basis"] == "shares_times_nav":
        open_points.append(
            f"{name}: the gross totals are shares times net asset value, not reported amounts."
        )
    reported = product["reported_cash_net"]
    basis = cash if settled is None else settled
    result = {
        "issuer": product["issuer"],
        "product": product["product"],
        "share_class": product["share_class"],
        "net_capital": came["total"] - left["total"],
        "cash_creations": cash_in,
        "cash_redemptions": cash_out,
        "cash_net": cash,
        "cash_net_settled": settled,
        "known_in_kind": {"creations": came["in_kind"], "redemptions": left["in_kind"]},
        "reported_cash_net": reported,
        "reported_less_calculated": None if reported is None else reported - basis,
        "reported_is_possible": None
        if reported is None
        else reported.low <= basis.high and reported.high >= basis.low,
    }
    return result, open_points


def _route(values: dict[str, Any]) -> Finding:
    start, end = values["period_start"], values["period_end"]
    if end < start:
        refuse(
            "CLOCK_MISMATCH", "$.period_end", "The window ends before it starts", "Give the window in order."
        )
    if values["observed_at"].date() < end:
        refuse(
            "CLOCK_MISMATCH",
            "$.observed_at",
            "The window had not ended yet",
            "Observe the totals on or after the last day of the window.",
        )
    seen: set[tuple[str, str, str]] = set()
    rows, unresolved = [], []
    for i, product in enumerate(values["products"]):
        key = (product["issuer"], product["product"], product["share_class"])
        if key in seen:
            refuse(
                "DUPLICATE",
                f"$.products[{i}]",
                "The same share class appears twice",
                "Give each share class once, or its flow is counted twice.",
            )
        seen.add(key)
        row, points = _one(product, f"$.products[{i}]")
        rows.append(row)
        unresolved += points
    settled = [r["cash_net_settled"] for r in rows]
    unresolved.append(
        "Which market the cash reached, on which day, and who traded: an issuer's capital route does not say."
    )
    return Finding(
        output={
            "products": rows,
            "net_capital": total(r["net_capital"] for r in rows),
            "cash_net": total(r["cash_net"] for r in rows),
            "cash_net_settled": None if None in settled else total(settled),
        },
        scope={
            "currency": values["currency"],
            "unit": values["unit"],
            "valuation": values["valuation"],
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
        },
        assumptions=[
            "All amounts use the same currency, unit, window and valuation.",
            "Unknown in-kind parts do not depend on each other. If they do, the true range is narrower.",
            "Settled cash = cash part - rise in receivable + rise in payable + cash fees.",
        ],
        unresolved=unresolved,
        coverage={
            "products": len(rows),
            "products_with_known_route": sum(r["cash_net"].known for r in rows),
        },
        residual=[r["reported_less_calculated"] for r in rows],
    )


CAPABILITIES: tuple[Capability, ...] = (
    capability(
        "fund_cash_route",
        validation="exact_accounting",
        about="Split a fund's creations and redemptions into cash and coins. Unknown parts stay a range.",
        never="It is not the size, time or party of a coin purchase, and not an input for the daily engine.",
        fields=_FIELDS,
        work=_route,
    ),
)
