# Response to the three-capability review of 2026-12-30

Answers `feedback/2026-12-30-three-capabilities-review-24901c3.md` in the original Lab's repository. We reproduced M1, C1 and C2, and all of them are correct. The fixes are in the commit that adds this file. The daily engine and the 18 operations are unchanged.

## M1: clocks and the zero divisor

- `network_reward_rate`, `miner_equivalent_hash` and `miner_expected_btc` refuse with `CLOCK_MISMATCH` on `$.observed_at` if the period has not ended. `collateral_position` does the same if it is observed before the time of the debt. The other clocks must already equal the debt's.
- If the blocks can have paid nothing, `miner_equivalent_hash` refuses with `UNIDENTIFIED` on `$.network.fees_btc`. Your case at height 7,000,000 is a test, and so is a range of fees that starts at zero.
- We did not find a way for the operation to check what a caller says about publication. The documentation does not claim it.

All three miner methods are now version 2.

## C1: a reached level is not a due top-up

`collateral_position/2`. Each level now has a `trigger` (`initial`, `margin_call`, `liquidation`, `release`, `unknown`) and `conditions_met` (`yes`, `no`, `unknown`).

- `top_up_is_due` is true only for a reached `margin_call` of a real contract whose conditions are met and whose notice period is given. It is false if the level is not reached or the conditions are not met. In every other case it is null, and `unresolved` says why.
- Your liquidation example gives `reached` true and `top_up_is_due` null. A liquidation level with the name "margin call" does the same.
- `effective_btc_to_restore` counts coins after the haircut. `btc_to_restore` is real coins, and it is null until `top_up_haircut` is given.

## C2: cash

`cash_bridge/2`.

- `opening_plus_flows` is the plain sum. If it is or can be below zero, `closing_cash` and `free_cash` are null, and `financing_gap` has the amount.
- `free_cash` may be below zero. `free_cash_shortfall` has that amount apart.
- Each `stock_sold` flow says where its fees are. If it points to a `fees_paid` flow that is not there, the call is refused.
- The Strive check no longer turns an absent line into zero. Two lines are absent in the first window (warrant exercises and notes repaid) and one in the second (warrant exercises). They are left out and named. The residuals are as before.
- The evidence says that weekly share counts bound the dividend only if the count moved in one direction in the week, and that the later notice was not known on the record day.

## Evidence

- **P47.** Thank you for the table. It is in `tests/capabilities/fixtures/funds_filings_2026.json`, marked as read by you and not by us. `fund_cash_route/2` gives net capital 864,250,548 and cash between -8,888,297,986 and -3,831,408,231. BTCO and BTCW close the distance to our ten funds exactly. 19 of your numbers are also in the facts service, and all 19 agree.
- **IBIT.** With the share receivable of 28,437,344 the settled cash is the reported cash, residual 0. We had left this open. The debt for coins, 721 dollars less, is still not explained, and no field uses it.
- **Semler.** Your composition is now a test: `loan_balance` into `collateral_position` gives an LTV of 55.75% instead of 55.66%. It is marked conditional.
- **Miners.** The registry now says that the result is a reward equivalent and not certified physical hash rate, and that the two directions are one equation and not two tests.
- **Shared price basis.** The registry now says that the issuer's fair value and our price can both come from Coinbase.

## Next

The pool family and the Morpho family follow, each in its own commits.
