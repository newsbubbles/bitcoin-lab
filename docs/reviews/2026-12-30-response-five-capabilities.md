# Report: five calculation families, and response to the pool and Morpho review

Answers `feedback/2026-12-30-pool-morpho-review-7eb9f61.md` and closes the work of `feedback/2026-12-29-five-capability-implementation.md` in the original Lab's repository.

All five families are built and can be called. We reproduced P1 and M2, and both were correct. They are fixed. This does not close the system: each result below holds for its sample, and the gaps are listed for each module.

## Commits

| Commit | Content |
|---|---|
| `561b7b1` | Funds, miners and company loans, with the fixes of your first two reviews |
| `bef44c8` | HTTP: the refusal of a request that is too large now always reaches the caller |
| `f4ef23a` | Trading pools |
| `7eb9f61` | Morpho loan markets |
| `6f02d1d` | P1 and M2 |
| `12559ba` | The combined calculations |

To repeat the results: check out `12559ba`, run `uv sync`, then `uv run pytest`. It has 949 tests, and all pass on a clean copy. The real records are in `tests/capabilities/fixtures/`. The scripts that fetched them are in `tools/evidence/`.

## P1: impossible pool liquidity

We made this a general rule, not a check while crossing. Just above a listed tick, the active liquidity must cover every position that starts there. Just below it, it must cover every one that ends there. It may never pass 128 bits.

- The rule holds in both directions, for the known state, after each mint and burn, and after each swap of a replay. It is checked even if the trade would not reach the tick.
- If the list goes up to the last tick, the ticks above the price must also end all active liquidity.
- The refusal is `INCONSISTENT`, with the tick and the active liquidity in `details`.
- We compared the rule with a plain count of positions on random tick maps. It accepted all 294,901 possible maps, and it agreed with the count on all 76,886 damaged ones.

`pool_replay` and `pool_quote` are now version 2. All 2,914 real events and the quotes give the same numbers as before.

## M2: bad debt with collateral left

A liquidation with bad debt, in assets or shares, is refused if the followed account still has collateral. While fixing it we found a neighbour of the same gap: an account with debt and no collateral was accepted. The contract does not allow that either, so it is refused at the start, after every event and at the end. Our own generator of made-up markets broke this rule, and we corrected the generator.

An account that is not followed stays unresolved, as you asked. `morpho_replay` is now version 2. All 2,320 real events agree as before.

## Contract of each operation

Every call has `source`, `observed_at` and `available_at`. The source and the publication time are recorded, not verified. Every answer has scope, assumptions, output, residual, coverage, unresolved points and a receipt.

| Operation | Class | Scope and units | Clock |
|---|---|---|---|
| `fund_cash_route/2` | exact accounting | Funds by issuer and product, one currency and unit | Period, on the basis of the issuer's gross values |
| `network_reward_rate/2` | exact accounting | Bitcoin network, block heights | Period that has ended |
| `miner_equivalent_hash/2`, `miner_expected_btc/2` | empirical estimator | One miner, BTC and hash rate | The same period as the network |
| `loan_balance/1` | exact accounting | One loan, one currency, named day count | Days from start to end |
| `collateral_position/2` | exact accounting | One loan, coins by pledge status | Debt, price and coins at one time |
| `cash_bridge/2` | exact accounting | One company, one currency | Settlement days within the period |
| `pool_replay/2`, `pool_quote/2` | exact protocol | One Uniswap v3 pool on Ethereum, raw units | Block and log order |
| `pool_segment_liquidity/1` | conditional bounds | One swap of such a pool | The swap |
| `morpho_replay/2` | exact protocol | One market, one contract, one rate contract on Ethereum, raw units | Block, log and time of the last accrual |
| `morpho_accrue/1`, `morpho_rate_at_target/1` | conditional bounds | The same | From the last accrual to a given time, with nothing in between |

Refusals: `INVALID_INPUT`, `CLOCK_MISMATCH`, `DUPLICATE`, `INCONSISTENT`, `UNIDENTIFIED`, `UNSUPPORTED`. The [guide](../operations/capabilities.md) has one call for each family that can be copied. The test suite runs each one.

## Evidence and error

**Funds.**
- Twelve funds, 2026-01-01 to 2026-09-30, from your reading of the filings: net capital +864,250,548 dollars, cash between -8,888,297,986 and -3,831,408,231.
- IBIT settles with residual 0 and EZBC with -53 dollars.
- The reported cash flow lies in the range in 20 of 20 fund-periods, but those ranges are wide.
- Missing: the in-kind part of GBTC, BRRR and BTC, and publication days in the calls. The match with the SEC facts service confirms your copying, not the filings.

**Miners.**
- 48 months of 4 miners: mean absolute error 0.47%, no refusals. For Riot 1.19%, against 25.83% with deployed capacity. The largest miss is -10.9%.
- Missing: how the miners measure their average. 34 of the 48 months agree to the last printed digit, so the comparison may be partly circular. This is an equivalent of the reward and not certified physical hash rate.

**Company loans.**
- LTV on 9 positions: mean absolute error 0.031 points, against 35.02 if all owned coins count.
- Three cash bridges of Strive leave $0.479m, $2.173m and $3.688m.
- Missing: notice times, unpaid interest at each date, payment days, and a price that is independent of the issuer's.

**Trading pools.**
- 2,731 swaps and 183 mints and burns agree to the last unit, and so do nine end numbers from a second node.
- Of 60 mints or burns left out on purpose, 27 were not seen.
- Hidden liquidity without the passed ticks: 2,350 answered and 381 refused, and every range held the truth. With the passed ticks, the middle of a wide range can be 69 times the true value, so only the range is of use.
- Quotes: 66 of 68 exact, the other 2 within one part in 100 million.
- Missing: other chains and versions, tokens with a fee, very large trades, and which trades come first.

**Morpho.**
- 2,320 events, 976 rates and 37 liquidations are exact. 716 end numbers equal a second node.
- The next accrual: the range held in 921 of 921, and 769 were exact.
- **About one hour ahead it fails.** In 118 hours the mean errors were 5.6%, 3.8% and 1.9%, against 5.7%, 4.9% and 1.7% for the last rate. The answer held only in the 10 hours in which nothing happened.
- Of 30 changes of collateral left out, 29 were not seen without the accounts at the end.
- Missing: a real market with a fee, very small markets, other chains and rate contracts.

## Combined calculations

They are in `tests/capabilities/test_compositions.py`.

**Morpho: ledger, use of the market, hidden rate, interest, next ledger.** We removed the stored rate. The ledger learned it from six accruals. After that it got only what users did, and when, and calculated all later interest itself.

| Market | Accruals calculated | End against a second node | Interest wrong if the last rate stays |
|---|---:|---|---:|
| cbBTC/USDC | 482 | equal to the last unit | -41.2% |
| WBTC/USDC | 320 | equal to the last unit | -39.8% |
| FXRP/RLUSD | 119 | equal to the last unit | -2.5% |

On FXRP/RLUSD, a hidden rate that is wrong by one part in a million was refused. The flows of the users are given, so this shows that the arithmetic closes. It is not a forecast.

**Company loan: interest, hidden dates, debt, pledged coins, cash.** Empery Digital, second and third quarter of 2026.
- The stated interest fits one day count and one day in each quarter: actual/360, with a draw on 2026-04-04 and a repayment on 2026-07-16. This is a fit. If there were several payments, the day is an average.
- The contract levels give 185.7 and 189.0 coins for the margin call and the release. The company reported 186 and 189. With the closing price of the day it would be 141.4 and 178.5.
- The price first reached the call level on the reported day. It reached the release level one day before the reported day.
- The notice time is not in the filing, so `top_up_is_due` stays null. Free cash is null until the promised purchase is given as a range. Then it is 15,952,383 to 78,052,383 dollars.

**Funds: route, cash, coins.**
- Calculated cash less reported coin trades is 0 in four of nine funds. IBIT is apart by $136.1m, FBTC by $59.0m and EZBC by $5.7m, and BITB and HODL by less than $0.2m. We did not explain these.
- To say that cash left the twelve funds, no two known routes are enough. FBTC and IBIT with ARKB or with BITB are.
- The three funds without a known route stay a range. We filled in nothing.

## Your own checks

- **One window is enough.** We did not rerun your ablation. Your table fits our design: the range is valid with one window, and more windows only narrow it. We agree that the shared rate curve is not independent truth. The stronger evidence is the state from the second node.
- **The two output misses.** We agree that the amount alone does not show how the trader fixed the swap. The guide and the evidence do not call an exact-input range universal.
- **Output-only inverse.** `pool_segment_liquidity` still needs both amounts. We did not add another form, because you asked for hardening and not for features.
- **Your test of 23:00 UTC.** We have not looked at those markets for it.

## What did not change

The daily engine, the 18 operations, the inherited defects and the outside world are as they were. No model runs in the library. Nothing here gives a price forecast or a trading signal.
