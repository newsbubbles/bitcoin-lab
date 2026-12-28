# Audit of the original Lab

Source: https://github.com/newsbubbles/bitcoin-systems-lab at commit `c4fe337e033ad094a84e43df0fec814c4839bcbf`, version 0.4.0. Its own test run passes ("All tests passed", Node 24.14.0). Nothing in that repository or its live deployment was changed.

Every finding marked "shown" was demonstrated by running the original. "Read" means it follows from the code and was not run. **The port keeps every behaviour listed here** unless `docs/migration/declared-differences.md` says otherwise. Fixing any of them changes results and needs the owner's approval.

## Shape of the original

- 28 parameters, 9 presets, 9 built-in relationships, 18 operations. No dependencies.
- `engine.js` holds the daily transition. `ops.js` holds scenarios, experiments, forecasts, paper accounts and schemas. `relationships.js` holds the expression language, inversion, composition, fitting and benchmarks. `api.js` adds HTTP and MCP.
- Dependencies run one way: `api` → `ops` → `relationships` and `engine`.
- One `q` object mixes fixed configuration, starting conditions and daily inputs. The same inputs apply every day, so an outside world cannot send different inputs on different days.
- Economic state is `day, price, realcap, supply, holders, bases, ex, depth, oi, vuln, ret`. The other ten row fields are diagnostics.

## Order of one day

1. Issue new coins to miners, up to the 21 million cap, at the opening price.
2. Move OTC coins between sticky holders and institutions at the opening price.
3. Move the exchange custody overlay.
4. Add futures exposure, then shift the vulnerable side.
5. Draw three random numbers. They are drawn even when noise is zero.
6. List the nine requested spot flows.
7. Update depth from custody, liquidity provision, refill and yesterday's return.
8. Iterate forced exits three times against the unconstrained flow.
9. Net the flows by owner, clip sales to holdings, scale purchases to dealer inventory.
10. Set the price from the constrained net flow. Settle at the mean of the opening and closing price.
11. Reprice rotated sticky coins. Update realized cap, vulnerability and the ledger check.

## Bugs

| Id | Finding | Evidence | Effect |
|---|---|---|---|
| B-1 | With `hedge = 0`, forced exits push vulnerability the wrong way. The sign is read from the hedged flow, which is zero. | Shown: after 4,500 of long liquidations the long share goes from 0.5 to 0.55625. With `hedge = 20` it goes to 0.44375. | Long liquidation leaves longs looking more vulnerable. |
| B-2 | OTC leakage continues when no OTC transfer can happen. | Shown: institutions at 0 BTC, transferred amount 0, leakage flow still -600 $M/day. | Spot pressure with no cause. |
| B-3 | Synthetic calibration and test splits are not independent. Their seeds differ by a constant, and this generator turns that into a constant offset between the streams. | Shown: the offsets are 0.875524, 0.037652, 0.082723, 0.163659, 0.662578, 0.108671 for every experiment seed. | `benchmark_signal` skill has unknown bias. |
| B-4 | Nearby seeds are almost the same seed. | Shown: first draws for seeds 42 to 51 span 0.25235 to 0.25583. Seeds 1 to 999 span only 0.236 to 0.623. The limit of 999 is the range of the original's input control (`src/engine.js:35`), not a limit of the generator, which has 2^32 positions. With the default settings known, the first two whole-dollar closes identify every one of the 999 seeds (`tools/world_branches.py`). | The default ten seeds understate first-day dispersion. |
| B-5 | `worst_counterexamples` returns the first five failures, not the worst five. | Shown by frozen case `090_hypothesis_integers_and_failures`: trial 21 missed by the most, and trials 1 to 5 are listed. | Misleading name. |
| B-6 | Names from JavaScript's object prototype pass validation. | Shown: `overrides: {constructor: 5}` and a top-level `toString` are accepted. Operation `constructor` gives `OPERATION_ERROR`, not `UNKNOWN_OPERATION`. | Unknown fields are not always refused. |
| B-7 | Timestamps with no offset use the server's local zone. Impossible dates roll over (30 February becomes 2 March). Prose dates parse. | Shown. | The same request can mean different times on different machines. |
| B-8 | The fingerprint is 32 bits and reads half of each emoji. | Shown: "😀" and "😁" both give `26c73dde`. | It detects accidents. It does not prove a forecast was unchanged. |
| B-9 | The endpoint list in `describe_model` omits the six relationship routes. | Read. | Agents may not find them. |
| B-10 | A parameter's `step` is published but not enforced. | Shown by frozen case `045_off_step_value`. | Documentation only. |
| B-11 | A relationship benchmark can say `evaluated_not_promoted` when an error metric could not be calculated. | Shown: a prediction of 1e200 against 0 gives `rmse: null`. A prediction of 1e308 against -1e308 gives `mae`, `rmse` and `bias` all null. Found by review `4c2c01a-fuzz`, F2. | A null metric looks like a finished evaluation. |
| B-12 | A fit reports a data error as a grid error. | Shown: a row with the unit `WRONG` gives "No valid candidate in grid" on `parameter_grid`. Found by the same review, F4. | An agent corrects the wrong thing. |

## Model assumptions that can surprise

These are choices, not errors. A user of the Lab must know them.

| Id | Assumption | Consequence |
|---|---|---|
| M-1 | The dealer's coins are the only pool that buyers draw on, apart from same-day sellers. | Shown: at $10,000 with 900 $M/day of demand the dealer is empty on day 9. After that all demand is clipped and the price stays at 10,148. Only the line "Inventory constraint adjustment" shows it. |
| M-2 | Demand is converted to coins at the opening price and settled at the mean price. | Shown: a 600 $M request at depth 100 pays 618.55 $M. |
| M-3 | There is no cash. Buyers are never short of money. | Funded purchases must be enforced outside the Lab, or by an extension. |
| M-4 | Forced exits use the unconstrained flow, while the price uses the constrained flow. | Liquidations can occur in a market that hardly moves. |
| M-5 | Long and short additions both raise matched open interest by half their size. | A one-sided "new long" still creates matched exposure. |
| M-6 | The liquidity setting does not apply to the first day's starting depth. | Depth drifts on day 1 when `liquidity` is not 100. |
| M-7 | Price has a floor of $500 and no ceiling, depth stays in 20 to 15,000, a daily log return in ±0.25. | Extreme runs end on a bound. |
| M-8 | Five owner groups, their starting coins, and the constants 1200, 250000, 0.15, 0.85, 0.45 are in the code. | None is calibrated. None may be carried into a world as a fact. |
| M-9 | Scope and time agreement are checked for three identities only. | Other relationships accept mixed scopes without a warning. |
| M-10 | Inversion samples a grid. | A pair of roots inside one cell, or a root that only touches zero, can be missed. The result says so. |
| M-11 | A relationship benchmark checks each row's date against the training cutoff. It does not check the dates or scopes of the values inside the row. | Shown: an input dated a year after its target gives a skill of 1.0 with no warning. Found by review `4c2c01a-fuzz`, F3. Related to M-9 and E-2. |

## Numbers

- Units: money flows in $M per day, open interest in $M, realized cap in USD, holdings and custody in BTC.
- Coins are conserved to rounding: the original's own check allows 1e-5 BTC.
- One more invariant holds and is not checked by the original: realized cap equals the sum of holdings times cost basis, to about 5e-15 relative.
- Results depend on the last bit of `exp`, because the feedback loops carry it forward. JavaScript and the common C libraries differ in that bit for about 8% of inputs, so the port carries its own `exp` and `log`.

## Possible extensions

None of these is in the original, and none is in the port except snapshots. Each needs the owner's approval.

| Id | Missing today |
|---|---|
| E-1 | Snapshots and forks. The port adds these; they do not change any result. |
| E-2 | A separate time for when an observation became available. There is one `as_of` only. |
| E-3 | Accounting scope on every asset quantity, not only on three identities. |
| E-4 | Contract and method versions on observations. |
| E-5 | Bounds on an unknown from inexact inputs. Inputs are points, not ranges. |
| E-6 | A report of hidden states that fit equally well, and the observation that would separate them. |
| E-7 | A label on every output for observed, derived, estimated, hypothetical or unknown. Labels exist on inputs only. |
| E-8 | Cash, so that a purchase must be funded. See M-3. |
