"""Read each page again for the numbers in ``loan_records.json``, then save prices and Strive's cash facts."""

import html
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fetch import FIXTURES, get, save, sec_facts

PAGES = "https://www.stocktitan.net/sec-filings/{}.html"
PRICES = (
    "https://api.exchange.coinbase.com/products/BTC-USD/candles"
    "?granularity=86400&start={0}T00:00:00Z&end={0}T00:00:00Z"
)
HOURS = "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600&start={}:00:00Z&end={}:00:00Z"
STRIVE = 1920406
FLOWS = [
    "CashAcquiredFromAcquisition",
    "CashAndCashEquivalentsAtCarryingValue",
    "NetCashProvidedByUsedInOperatingActivities",
    "PaymentForAcquisitionCryptoAsset",
    "PaymentsOfDividendsPreferredStockAndPreferenceStock",
    "PaymentsOfStockIssuanceCosts",
    "PaymentsRelatedToTaxWithholdingForShareBasedCompensation",
    "PaymentsToAcquireEquitySecuritiesFvNi",
    "ProceedsFromIssuanceOfCommonStock",
    "ProceedsFromIssuanceOfPreferredStockAndPreferenceStock",
    "ProceedsFromWarrantExercises",
    "RepaymentsOfConvertibleDebt",
    "RepaymentsOfNotesPayable",
]


def words(page: str) -> str:
    text = get(PAGES.format(page)).decode("utf-8", "replace")
    text = re.sub(r"(?s)<(script|style).*?</\1>", " ", text)
    return re.sub(r"[\s\u200b]+", " ", html.unescape(re.sub("<[^>]+>", " ", text)))


missing: list[str] = []


def look(page: str, *wanted: str) -> None:
    text = words(page)
    for each in wanted:
        if not re.search(rf"(?<![\d.,]){re.escape(each)}(?!\d)", text):
            missing.append(f"{page} {each}")


known = json.loads((FIXTURES / "loan_records.json").read_text(encoding="utf-8"))
for row in known["collateral"]:
    coins = f"{int(row['pledged_btc']):,}"
    extra = [row[k] for k in ("stated_words", "start_words") if k in row]
    if "owned_btc" in row:
        extra.append(f"{float(row['owned_btc']):,}".removesuffix(".0"))
    look(row["page"], coins, row["principal_words"], row["value_words"], *extra)
for row in known["interest"]:
    look(row["page"], row["words"])
for row in known["dividends"]["months"]:
    look(row["page"], row["per_share"], f"{row['days']} business days")
for row in known["dividends"]["shares"]:
    look(row["page"], row["count"])
margin = known["margin"]
for row in [*margin["terms"], margin["coins_owned"], *margin["interest"], *margin["moves"]]:
    look(row["page"], row["words"])
    if "before_words" in row:
        look(row["before_page"], row["before_words"])
cash = margin["cash"]
amounts = [cash["opening"], cash["closing"], *(row["amount"] for row in margin["flows"])]
look(cash["page"], cash["restricted_words"], cash["promised_words"], *(f"{int(x):,}" for x in amounts))
print(len(missing), "numbers not found", *missing, sep="\n")

days = sorted({row["at"] for row in known["collateral"]} | {row["on"] for row in margin["moves"]})
closes = {day: str(json.loads(get(PRICES.format(day)), parse_float=str)[0][4]) for day in days}


def extremes(start: str, days: int, column: int, sign: int) -> dict[str, Any]:
    """The hours that set a new low (or high) since the start. They show when any price was first reached."""
    first, found, count = datetime.fromisoformat(start + "T00:00:00+00:00"), [], 0
    for day in range(0, days, 10):
        begin = first + timedelta(days=day)
        end = first + timedelta(days=min(day + 10, days)) - timedelta(hours=1)
        rows = json.loads(get(HOURS.format(f"{begin:%Y-%m-%dT%H}", f"{end:%Y-%m-%dT%H}")), parse_float=str)
        for row in sorted(rows, key=lambda r: int(r[0])):
            count += 1
            price = str(row[column])
            if not found or sign * float(price) > sign * float(found[-1]["price"]):
                found.append({"hour": f"{datetime.fromtimestamp(row[0], UTC):%Y-%m-%dT%H}", "price": price})
    return {"start": start, "days": days, "hours_answered": count, "new_extremes": found}


hours = {
    "about": "Hours, UTC, in which BTC-USD at Coinbase set a new low or high since the start",
    "call": extremes("2026-05-08", 28, 1, -1),
    "release": extremes("2026-08-07", 20, 2, 1),
}
facts = [
    x for x in sec_facts(STRIVE, FLOWS, "2025-12-31") if x["start"] in (None, "2026-01-01") and x["value"]
]
save(
    "loan_checks.json",
    {
        "prices": {"source": PRICES.split("?", maxsplit=1)[0], "at": "24:00 UTC", "usd": closes},
        "hours": hours,
        "strive": facts,
    },
)
