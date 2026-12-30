"""Read each page again for the numbers in ``loan_records.json``, then save prices and Strive's cash facts."""

import html
import json
import re

from fetch import FIXTURES, get, save, sec_facts

PAGES = "https://www.stocktitan.net/sec-filings/{}.html"
PRICES = (
    "https://api.exchange.coinbase.com/products/BTC-USD/candles"
    "?granularity=86400&start={0}T00:00:00Z&end={0}T00:00:00Z"
)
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
print(len(missing), "numbers not found", *missing, sep="\n")

days = sorted({row["at"] for row in known["collateral"]})
closes = {day: str(json.loads(get(PRICES.format(day)), parse_float=str)[0][4]) for day in days}
facts = [
    x for x in sec_facts(STRIVE, FLOWS, "2025-12-31") if x["start"] in (None, "2026-01-01") and x["value"]
]
save(
    "loan_checks.json",
    {
        "prices": {"source": PRICES.split("?", maxsplit=1)[0], "at": "24:00 UTC", "usd": closes},
        "strive": facts,
    },
)
