# State and inputs

Units are in the field names. `usd_m` means millions of US dollars.

## State

| Field | Meaning | Limits |
|---|---|---|
| `day` | Days since the start | 0 or more |
| `price_usd` | Price at the end of the day | 500 or more |
| `realized_cap_usd` | Sum of holdings times cost basis | Must equal that sum within 1e-9 of its size |
| `supply_btc` | Coins issued | 0 to 21,000,000 |
| `holdings_btc` | Coins by beneficial owner: sticky, active, inst, miner, dealer | Must add up to the supply within 1e-5 BTC |
| `cost_basis_usd` | Mean price at which each group got its coins | 0 or more |
| `exchange_btc` | Coins in exchange custody. Custody is not ownership. | 0 to the supply |
| `depth_usd_m` | Net spot flow that moves the price by about 1% | 20 to 15,000 |
| `open_interest_usd_m` | Matched futures exposure | 100 to 150,000 |
| `vulnerable_long_share` | Share of open interest on the long side that can be forced out | 0.05 to 0.95 |
| `last_return` | Yesterday's simple return | -0.25 to 0.3 |

## One day's inputs

A positive spot amount buys. A negative one sells.

| Field | Effect |
|---|---|
| `etf_usd_m`, `treasury_usd_m` | Spot demand by institutions. It moves coins and the price. |
| `active_usd_m`, `sticky_usd_m` | Spot demand by those groups. It moves coins and the price. |
| `expectation_usd_m` | Spot demand by active owners because of a belief |
| `otc_usd_m` | Coins from sticky holders to institutions. Only the leaked share is spot demand. |
| `long_usd_m`, `short_usd_m` | New futures exposure. Only the hedged share is spot demand. |
| `issuance_btc` | New coins for miners, who sell a fixed share of them |
| `deposit_btc` | Custody only. No owner changes. |
| `rotation_btc` | Sticky holders' own coins get a new cost basis. No owner changes. |

One request can be at most 1,000,000 $M or 21,000,000 BTC. The Lab cuts a sale to the coins that the owner holds, and purchases to the coins that are for sale. The receipt reports the difference as `clipped_usd_m`.

An announcement is not an input. It has an effect only if some actor decides to trade because of it.

## Refusals

| Code | Meaning |
|---|---|
| `INVALID_STATE` | A field is missing, unknown, of the wrong type or outside its limits |
| `INCONSISTENT_STATE` | Each field is possible, but together they are not |
| `INVALID_PARAMETERS` | A scenario parameter set is not complete and valid |
| `TIME_ORDER` | The inputs are not for the next day |
| `NON_FINITE_RESULT` | The arithmetic did not give a finite number. The day did not happen. |

Operations keep the original's own codes.
