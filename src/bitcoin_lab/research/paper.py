"""A long-only paper account. The caller holds the state; nothing here places an order."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.parameters import MODEL_VERSION
from bitcoin_lab.research.quotes import read_quote, read_time


def open_paper_account(x: Mapping[str, Any]) -> dict[str, Any]:
    quote, usd = read_quote(x["quote"]), x.get("usd", 1000.0)
    return {
        "version": MODEL_VERSION,
        "account": {
            "cash_usd": usd,
            "btc": 0,
            "initial_usd": usd,
            "as_of": quote["as_of"],
            "last_quote": quote,
            "peak_equity_usd": usd,
            "cumulative_cost_usd": 0,
            "steps": 0,
        },
        "note": "Paper-only account state. Save it in your harness; no custodial account or order.",
    }


def advance_paper_account(x: Mapping[str, Any]) -> dict[str, Any]:
    """Move to a target BTC share at the quoted price. The target holds after costs."""
    account, quote = x["account"], read_quote(x["quote"])
    read_quote(account["last_quote"])
    if read_time(quote["as_of"], "quote.as_of") <= read_time(account["as_of"], "account.as_of"):
        raise LabError(
            "TIME_ORDER",
            "quote.as_of",
            "New quotation must be strictly later than the saved account state.",
            "Wait for a later observation and use the previous paper account unchanged.",
        )
    price, target = quote["value"], x["target_btc_fraction"]
    fee, slippage = x["fee_bps"] / 10000, x["slippage_bps"] / 10000
    cash, btc = account["cash_usd"], account["btc"]
    held = btc * price
    marked = cash + held
    change = target * marked - held
    bought = sold = cost = 0.0
    if change > 0:
        notional = min(cash / (1 + fee + slippage), change / (1 + target * (fee + slippage)))
        bought, cost = notional / price, notional * (fee + slippage)
        cash -= notional + cost
        btc += bought
    elif change < 0:
        notional = min(held, -change / (1 - target * (fee + slippage)))
        sold, cost = notional / price, notional * (fee + slippage)
        cash += notional - cost
        btc -= sold
    cash, btc = max(0, cash), max(0, btc)
    equity = cash + btc * price
    peak = max(account["peak_equity_usd"], equity)
    return {
        "version": MODEL_VERSION,
        "account": {
            "cash_usd": cash,
            "btc": btc,
            "initial_usd": account["initial_usd"],
            "as_of": quote["as_of"],
            "last_quote": quote,
            "peak_equity_usd": peak,
            "cumulative_cost_usd": account["cumulative_cost_usd"] + cost,
            "steps": account["steps"] + 1,
        },
        "receipt": {
            "marked_before_usd": marked,
            "equity_after_usd": equity,
            "paper_btc_bought": bought,
            "paper_btc_sold": sold,
            "cost_usd": cost,
            "btc_fraction": btc * price / equity if equity else 0,
            "return_pct": 100 * (equity / account["initial_usd"] - 1),
            "drawdown_pct": 100 * (1 - equity / peak),
        },
        "note": "Hypothetical long-only reallocation at the supplied observed quote plus explicit costs. "
        "No execution claim or real transaction.",
    }
