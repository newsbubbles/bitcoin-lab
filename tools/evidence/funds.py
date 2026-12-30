"""US spot bitcoin funds: capital in and out, and the cash flow that each issuer reports apart from it."""

from fetch import SEC_FACTS, save, sec_facts

CREATIONS = [
    "StockIssuedDuringPeriodValueNewIssues",
    "TemporaryEquityStockIssuedDuringPeriodValueNewIssues",
    "PartnersCapitalAccountSaleOfUnits",
]
REDEMPTIONS = [
    "StockRedeemedOrCalledDuringPeriodValue",
    "PartnersCapitalAccountRedemptions",
    "StockRepurchasedDuringPeriodValue",
]
OTHER = [
    "TemporaryEquityIssuePeriodIncreaseOrDecrease",  # creations less redemptions, IBIT
    "StockIssued1",  # creations in kind, IBIT
    "ProceedsFromOtherEquity",  # creations in cash, IBIT
    "StockholdersEquityPeriodIncreaseDecrease",  # creations less redemptions, ARKB
    "NetCashProvidedByUsedInFinancingActivities",
    "ReceivableInvestmentSale",
    "PayableInvestmentPurchase",
    "PayableCommonStockRedeemed",
]
FUNDS = {
    "IBIT": 1980994,
    "FBTC": 1852317,
    "ARKB": 1869699,
    "BITB": 1763415,
    "GBTC": 1588489,
    "BTC": 2015034,
    "HODL": 1838028,
    "BTCO": 1855781,
    "EZBC": 1992870,
    "BRRR": 1841175,
    "BTCW": 1850391,
    "MSBT": 2103612,
}

save(
    "funds_sec_facts.json",
    {
        "source": "US Securities and Exchange Commission, company facts from the issuers' own filings",
        "url": SEC_FACTS,
        "retrieved": "2026-12-30",
        "currency": "USD",
        "funds": {
            name: {"cik": cik, "facts": sec_facts(cik, CREATIONS + REDEMPTIONS + OTHER, "2025-12-31")}
            for name, cik in FUNDS.items()
        },
    },
)
