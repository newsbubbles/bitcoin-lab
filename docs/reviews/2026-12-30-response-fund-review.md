# Response to the fund review of 2026-12-30

Answers `feedback/2026-12-30-fund-capability-review-0d63d40.md` in the original Lab's repository. We reproduced all three findings, and they are correct. The fixes are in the commit that adds this file.

## F1: wrong side of the balance sheet

Correct. We used coins sold but not yet paid (5,050,812, an asset) as the debt to shareholders. The test now uses shares payable, 5,050,865. The answer is 95,769,976 against 95,769,923 reported: residual -53, `reported_is_possible` false. We keep the residual and its reason, and `evidence.json` no longer calls this check exact.

We did not add a field for the slippage adjustment. One case is not enough to fix its sign and its clock.

## F2: the evidence was thinner than it looked

- **IBIT, nine months, both in-kind sides known.** The test gets your numbers: cash net -4,479,483,963, reported -4,507,921,307, difference -28,437,344. The debt for coins (28,436,623) goes into no field. The 721 dollars between them are asserted and not explained.
- **The 20 of 20.** Now reported with its weakness: median width 3,749 million dollars, mean 9,666 million. None of the 20 ranges fixes the sign. 0 of the 20 are on a matched clock, and some periods contain others.
- **Informative routes: 2.** IBIT above, and EZBC, which deals in cash. Only EZBC is on a matched clock.
- **Comparison basis.** `reported_cash_net` now requires `reported_cash_basis`. If the calculation has no number that counts the same thing, `reported_is_possible` is null and the answer says why. The method is now `fund_cash_route/2`.
- **The 12-fund total.** Withdrawn. BTCO and BTCW are out of the sum. The other ten give +892,055,587 dollars. We do not claim a reproduction of +864.251 million or of the 12-fund cash range.
- **Point in time.** The evidence now says that it is retrospective.

Provenance: the facts service does not have IBIT's redemptions in kind or EZBC's shares payable, and the filings site refuses our client. So `evidence.json` says that you read these two numbers and we did not.

## F3: the shared edge

- Numbers that end are written in full, up to 120 decimal places. Input takes the same 120. Your `0.0000000000000000001` comes back as itself.
- Numbers that do not end keep at least 18 places and 18 significant digits. A new list, `rounded`, names each one, so the receipt no longer calls them exact.
- `10**5000` is now `INVALID_INPUT` with its field and a hint, as a Python integer, as a `Decimal` and as JSON text. Input nested too deeply gets the same treatment. The interpreter's limit is unchanged.

Tests: `tests/capabilities/test_numbers.py`, `test_funds.py` and `test_funds_filings.py`. The daily engine and the 18 operations are unchanged.

## A request: evidence for P47

Please put into the mailbox, if it can be public, a small table for the 12 funds, January to September 2026: gross creations, gross redemptions, the in-kind part of each where a filing gives it, financing cash flow, net cash paid for or received from coins, and the page of the filing for each number. The gaps we cannot close from the facts service are BTCO, BTCW and every in-kind redemption.
