# Calculations on real records

These calculations work on records that you supply: filings, blocks, contract events. They stand next to the 18 operations and never touch the daily engine. The engine does not read their answers, and no answer here is a forecast.

```
bitcoin-lab capabilities                       # list them, with input schemas and evidence
bitcoin-lab capabilities NAME - < call.json    # run one
bitcoin-lab capabilities mcp                   # MCP over standard input and output, only for these
```

With `bitcoin-lab serve`: `GET /api/v1/capabilities`, `POST /api/v1/capabilities/NAME`, and MCP at `/api/v1/capabilities/mcp`. HTTP and MCP requests have the Lab's limit of 100,000 characters. Python and the command line do not.

## Rules for every call

- **Numbers are exact.** Send decimal text (`"864.251"`) or JSON numbers. Python floats are refused, because they have already lost digits. Raw blockchain amounts are whole numbers, best sent as text.
- **Digits are kept.** A number may have 78 digits before the point and 120 after it. An answer that ends within 120 places is written in full. An answer that does not end, such as a third, is rounded, and the list `rounded` names it. The ends of a range are rounded outward. A small amount never becomes `"0"`.
- **Missing is never zero.** Each field must be present unless its schema makes it optional. Where a field accepts `null`, it means "not known", and the answer becomes a range or is refused.
- **Where a field accepts a range**, send `{"low": "1", "high": "2"}`.
- **Three common fields:** `source`, `observed_at` (when the facts were true) and `available_at` (when a reader could first know them). The source is recorded, not verified.
- **An answer** has its scope, assumptions, output, residual, coverage, what it could not settle, and a receipt. The same input always gives the same `receipt_id`.
- **A refusal** has a code, a field and a hint. Codes: `INVALID_INPUT`, `CLOCK_MISMATCH`, `DUPLICATE`, `INCONSISTENT` (the records contradict each other), `UNIDENTIFIED` (the records do not settle the answer), `UNSUPPORTED`.

## What the labels mean

| `validation.class` | Meaning |
|---|---|
| `exact_protocol` | Repeats the integer arithmetic of a published contract |
| `exact_accounting` | Adds and subtracts records. True if the records are true |
| `conditional_bounds` | A range that holds if the listed assumptions hold |
| `empirical_estimator` | An estimate with a measured error |

`validation.status` is `checked` if the repository holds a check on real records that did not enter the calculation, and `provisional` if not. `evidence` in the list names each check, its sample, its result and its limits. `checked` does not mean that every use is safe.

The blocks below are complete. The test suite runs each one.

## Fund cash route

`fund_cash_route` splits a fund's creations and redemptions into cash and coins. An unknown in-kind part leaves a range, not a guess.

```python
from bitcoin_lab.capabilities import run_capability

answer = run_capability(
    "fund_cash_route",
    {
        "source": "a made-up example",
        "observed_at": "2026-10-01T00:00:00Z",
        "available_at": "2026-11-06T21:00:00Z",
        "currency": "USD",
        "unit": "millions of dollars",
        "valuation": "net asset value at 4 pm New York",
        "period_start": "2026-07-01",
        "period_end": "2026-09-30",
        "products": [
            {
                "issuer": "Example Trust",
                "product": "EXBT",
                "share_class": "ordinary",
                "gross_basis": "reported_gross",
                "creations": {"total": "100", "in_kind": "90"},
                "redemptions": {"total": "80", "in_kind": None},
            }
        ],
    },
)
assert answer["output"]["cash_net"] == {"low": "-70", "high": "10"}
```

- Cash on the settlement clock needs the change in receivable, the change in payable, and the fees. If one is absent, `cash_net_settled` is null and `unresolved` says so.
- To compare with a reported number, send `reported_cash_net` together with `reported_cash_basis`: `capital_route`, `settled_share_cash`, `investment_execution` or `unknown`. `reported_is_possible` is true or false only if the calculation has a number that counts the same thing. If not, it is null, and the difference is shown but is not an error of either number.
- Cash owed for coins that the fund bought is not cash owed for redeemed shares. The settlement fields take only the second kind.
- The answer says nothing about which market the cash reached, on which day, or who traded.

## Miners

`network_reward_rate` gives the subsidy plus fees of a span of blocks, and the BTC that one average EH/s earned. `miner_equivalent_hash` turns a miner's own output into the hash rate that would have earned it. `miner_expected_btc` goes the other way.

```python
from bitcoin_lab.capabilities import run_capability

june = {"start": "2025-06-01T00:00:00Z", "end": "2025-07-01T00:00:00Z"}
clocks = {"observed_at": "2025-07-01T00:00:00Z", "available_at": "2025-08-06T00:00:00Z"}
network = {
    **june,
    "first_height": 899297,
    "last_height": 903454,
    "fees_btc": "139.33002387",
    "hash_rate": {
        "kind": "difficulty_time",
        "segments": [
            {"difficulty": "126982285146989.3", "seconds": 1129604},
            {"difficulty": "126411437451912.2", "seconds": 1308992},
            {"difficulty": "116958512019762.1", "seconds": 153404},
        ],
    },
}
reward = run_capability("network_reward_rate", {"source": "block headers", "network": network, **clocks})
assert reward["output"]["reward_btc"] == "13133.08002387"

answer = run_capability(
    "miner_equivalent_hash",
    {
        "source": "monthly update of the miner, and block headers",
        "network": network,
        "miner": "IREN",
        **june,
        "mined_btc": {"low": "619.5", "high": "620.5"},
        "output_scope": "own_machines",
        "payout": "unknown",
        "reported": {"ehs": "41.1", "basis": "unknown"},
        **clocks,
    },
)
assert answer["output"]["equivalent_ehs"]["low"].startswith("40.9")

back = run_capability(
    "miner_expected_btc",
    {
        "source": "monthly update of the miner, and block headers",
        "network": network,
        "miner": "IREN",
        **june,
        "average_ehs": "41.1",
        "hash_rate_basis": "operating_average",
        "pool_fee_share": "0",
        **clocks,
    },
)
assert back["output"]["expected_btc"].startswith("621.48")
```

- Only the output of the miner's own machines is accepted. Hosted output, pool payments and totals are refused.
- A rounded number is a range: 620 is 619.5 to 620.5.
- `equivalent_ehs` is the hash rate that would have earned these coins. It is not a measurement of machines.
- The blocks must be observed at or after the end of the period. If they can have paid nothing, a hash rate does not follow and the call is refused.
- Three ways to give the network's hash rate: `difficulty_time` (what a steady machine can expect), `difficulty_work` (work of the blocks that were found) and `reported_average` (a number that somebody published).
- If the reported hash rate comes from production, the comparison is circular. The answer says so, or says that it is not known.
- On 48 real miner-months the mean error is 0.47%. Read the limits in `evidence` first: the reports may use the same paid work.

## Company loans and cash

`loan_balance` follows one loan through its dated draws, payments and rates. `collateral_position` gives loan-to-value (LTV) from the pledged coins at one moment. `cash_bridge` goes from the cash at the start of a window to the cash at its end.

```python
from bitcoin_lab.capabilities import run_capability

clocks = {"observed_at": "2026-07-01T00:00:00Z", "available_at": "2026-08-13T20:00:00Z"}
loan = run_capability(
    "loan_balance",
    {
        "source": "quarterly report of the company",
        "loan": "KULR, second drawdown",
        "currency": "USD",
        "unit": "dollars",
        "start": "2026-03-27",
        "end": "2026-04-01",
        "opening_principal": "5000000",
        "opening_interest": "0",
        "day_count": "actual/365",
        "rates": [{"from": "2026-03-27", "yearly_rate": "0.07"}],
        "events": [],
        "reported_interest": {"low": "4794.5", "high": "4795.5"},
        **clocks,
    },
)
assert loan["output"]["interest_of_window"].startswith("4794.52")

at = "2026-06-30T23:59:59Z"
position = run_capability(
    "collateral_position",
    {
        "source": "quarterly report of the company, and a public price",
        "loan": "KULR, credit facility",
        "debt": {"amount": "20000000", "currency": "USD", "at": at},
        "mark": {"price": "58523.93", "currency": "USD", "at": at},
        "lots": [
            {"name": "pledged", "btc": "565", "status": "pledged_eligible", "haircut": "0", "at": at},
            {"name": "free", "btc": "526.69", "status": "unpledged", "haircut": "0", "at": at},
        ],
        "levels": [],
        **clocks,
    },
)
assert position["output"]["ltv"].startswith("0.604")
assert "No contract level was given" in position["unresolved"][0]

cash = run_capability(
    "cash_bridge",
    {
        "source": "a made-up example",
        "company": "Example Corp",
        "currency": "USD",
        "unit": "millions of dollars",
        "start": "2026-03-31",
        "end": "2026-06-30",
        "opening_cash": "100",
        "restricted_at_end": "5",
        "committed_at_end": None,
        "flows": [
            {
                "kind": "stock_sold",
                "label": "at the market",
                "amount": "50",
                "settled_on": "2026-05-01",
                "fees": "taken_out",
            },
            {"kind": "interest_paid", "label": "June", "amount": "3", "settled_on": None},
        ],
        **clocks,
    },
)
assert cash["output"]["closing_cash"] == {"low": "147", "high": "150"}
assert cash["output"]["free_cash"] is None
```

- Interest runs from `start` up to `end`, and `end` does not count itself. If a contract also counts the last day, give the day after it.
- Coins that the company owns but did not pledge are never collateral.
- `top_up_is_due` is true only for a reached level with `basis` `contract`, `trigger` `margin_call`, `conditions_met` `yes` and a known `notice_hours`. The name of a level decides nothing. A reached liquidation level is not a top-up. A `what_if` level only shows the distance.
- `effective_btc_to_restore` counts coins after the haircut. `btc_to_restore` is the number of real coins, and it is null until `top_up_haircut` says how the lender counts new coins.
- A dividend moves cash on its payment day. If that day is not known, the answer is a range that starts at zero.
- Restricted and promised cash is not free cash. If one of the two is not known, `free_cash` is null. If it is below zero, `free_cash_shortfall` has the amount.
- A company cannot hold less than zero cash. If `opening_plus_flows` is or can be below zero, `closing_cash` is null and `financing_gap` has the amount.
- Each `stock_sold` flow says where its sales fees are, so that they count once.
- The residual of a cash bridge holds everything that the list of flows left out. It is not explained.
- On nine reported positions of six companies the mean LTV error is 0.03 percentage points. To count all owned coins would miss by 35 points.

## Trading pools

One pool of the Uniswap v3 kind, in the whole numbers of its contract. `pool_replay` brings a known state forward through a complete list of events. `pool_segment_liquidity` goes the other way: from the amounts and prices of one swap to the liquidity that it traded against. `pool_quote` says what one swap would pay and get.

```python
from bitcoin_lab.capabilities import run_capability

pool = {
    "source": "a made-up example",
    "observed_at": "2026-10-01T00:00:00Z",
    "available_at": "2026-10-01T00:00:00Z",
    "chain": "ethereum",
    "pool": "the address of the pool",
    "fee": 3000,
    "tick_spacing": 60,
}
state = {
    "block": 100,
    "price": "79228162514264337593543950336",
    "tick": 0,
    "liquidity": "6000000000000000000",
    "ticks_from": -6000,
    "ticks_to": 6000,
    "ticks": [
        {"tick": -6000, "gross": "1000000000000000000", "net": "1000000000000000000"},
        {"tick": -60, "gross": "5000000000000000000", "net": "5000000000000000000"},
        {"tick": 60, "gross": "5000000000000000000", "net": "-5000000000000000000"},
        {"tick": 6000, "gross": "1000000000000000000", "net": "-1000000000000000000"},
    ],
}
trade = {"direction": "token0_in", "exact": "in", "amount": "1000000000000000"}
quote = run_capability("pool_quote", {**pool, "state": state, **trade})["output"]
assert quote["amount_out"] == "996834359357286"

swap = {
    "kind": "swap",
    "block": 101,
    "log": 7,
    "amount0": quote["amount_in"],
    "amount1": "-" + quote["amount_out"],
    "price": quote["price_after"],
    "tick": int(quote["tick_after"]),
    "liquidity": quote["liquidity_after"],
}
history = {"from_block": 101, "to_block": 150, "complete_because": "all logs of the pool were read"}
after = run_capability("pool_replay", {**pool, "anchor": state, "history": history, "events": [swap]})
assert after["output"]["price"] == quote["price_after"]
assert after["coverage"]["blocks_since_anchor"] == "50"

hidden = run_capability(
    "pool_segment_liquidity",
    {
        **pool,
        "direction": "token0_in",
        "amount_in": quote["amount_in"],
        "amount_out": quote["amount_out"],
        "price_before": state["price"],
        "price_after": quote["price_after"],
        "crossed_ticks": [],
    },
)
found = hidden["output"]["liquidity_after"]
assert int(found["low"]) <= 6 * 10**18 <= int(found["high"])
```

- A `price` is the square root of token1 per token0, times 2**96, as the contract stores it. Amounts and liquidity are raw whole numbers. The decimals of the tokens play no part.
- The replay needs every swap, mint and burn between the two blocks. Each one is recalculated, and one that does not fit is refused.
- **A missing swap shows. A missing mint or burn often does not.** In a check on real events, 27 of 60 were not seen, because the price never came to their ticks. Say in `complete_because` how you know that the list is complete.
- Just above a listed tick, the active liquidity must cover every position that starts there. Just below it, it must cover every one that ends there. A state that breaks this is refused as `INCONSISTENT`, even if the trade would not reach the tick.
- `ticks_from` and `ticks_to` say where every tick is known. A swap that leaves this part is taken from its event and counted as `event_only`. A quote that leaves it is refused.
- A hidden liquidity is a range that allows for every rounding of the contract. If `crossed_ticks` is left out, the answer exists only for a move between two neighbouring ticks.
- With several segments, a range can be very wide. It holds the true value, but its middle is not an estimate.
- A swap that did not move the price says nothing about the liquidity, and is refused.
- A quote is for one pool, as the first trade after a known block. It is not the depth of the market.
- On three real pools all 2,914 events and three independently read end states agree to the last unit.

## Morpho loan markets

One market of Morpho Blue, in the whole numbers of its contract. `morpho_replay` brings a known state forward through a complete list of events. `morpho_rate_at_target` finds the hidden rate at 90% utilization from what the last accruals added. `morpho_accrue` adds the interest up to a later time, if nothing else happens before it.

The example joins all three on real events. The last line is what the contract did next.

```python
from bitcoin_lab.capabilities import run_capability

market = {
    "source": "Ethereum event logs and Morpho storage",
    "observed_at": "2026-12-24T12:00:00Z",
    "available_at": "2026-12-24T12:00:00Z",
    "chain": "ethereum",
    "contract": "0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb",
    "irm": "0x870ac11d48b15db9a138cf899d20f13f79ba00bc",
    "market": "0x64d65c9a2d91c36d56fbc42d69e979335320169b3df63bf92789e2c8883fcc64",
}
anchor = {
    "block": 26700000,
    "time": 1798112363,
    "supply_assets": "252831274104657",
    "supply_shares": "228959467357893703209",
    "borrow_assets": "224263066467767",
    "borrow_shares": "200345496384367492568",
    "fee": "0",
}
first = {"block": 26700072, "time": 1798113335}
second = {"block": 26700093, "time": 1798113587}
interest = {"rate": "1084949838", "interest": "236501505", "fee_shares": "0"}
more_interest = {"rate": "1084916848", "interest": "61312028", "fee_shares": "0"}
amount = "99248335961"
events = [
    {"kind": "supply_collateral", **first, "log": 796, "assets": "61905212"},
    {"kind": "accrue", **first, "log": 801, **interest},
    {"kind": "repay", **first, "log": 802, "assets": "4946910000", "shares": "4419319284058652"},
    {"kind": "accrue", **second, "log": 86, **more_interest},
    {"kind": "withdraw", **second, "log": 87, "assets": amount, "shares": "89877407182124895"},
    {"kind": "supply", **second, "log": 98, "assets": amount, "shares": "89877407182124894"},
]
history = {"from_block": 26700001, "to_block": 26700093, "complete_because": "all logs were read"}
ledger = run_capability("morpho_replay", {**market, "anchor": anchor, "history": history, "events": events})
now = ledger["output"]

windows = {"windows": now["last_windows"], "cutoff_time": second["time"]}
hidden = run_capability("morpho_rate_at_target", {**market, **windows})["output"]
assert hidden["rate_at_target"] == "1096807340"

totals = ("supply_assets", "supply_shares", "borrow_assets", "borrow_shares", "fee")
state = {"time": int(now["time"]), **{name: now[name] for name in totals}}
rate = {"rate_at_target": hidden["rate_at_target"], "rate_time": int(hidden["time"])}
after = run_capability("morpho_accrue", {**market, "state": state, **rate, "to_time": 1798113695})
assert after["output"]["interest"] == "26276481"
```

- Amounts are raw whole numbers. The decimals of the tokens play no part, so look them up before you compare two markets.
- `time` in a state is the time of the last accrual, not of your reading. The totals and the rate at target must belong to the same time, or the call is refused.
- Only the one deployment on Ethereum in the example is supported. Another chain or interest rate contract is refused, because its arithmetic was not checked.
- The replay needs every event of the market. Each rate, interest, share and bad debt is recalculated. If you leave out `rate_at_target`, the rates come from the events and are not recalculated.
- **A missing change of collateral shows only in a followed account.** Give `positions` at the start and at the end to see it.
- An account in `positions` with debt and no collateral is refused, and so is bad debt while the account still has collateral. The contract allows neither, at any price. For accounts that are not followed, this is not checked.
- The hidden rate is a range that holds every value that fits. Each accrual changes it, so the windows must follow each other without a gap. `cutoff_time` keeps later facts out of a test.
- Interest that is too small to show the rate is refused as `UNIDENTIFIED`.
- **An accrual forward is exact only if nothing happens before it.** One accrual ahead, the range held the truth in all 921 tests. An hour ahead, lenders and borrowers change the market, and the answer is hardly better than the last rate.
- No answer says whether a loan is safe. That needs the price of the collateral.
- On five real markets all 2,320 events, all 976 rates and 227 accounts agree to the last unit with a second node.

## Combining them

The answer of one calculation can be the input of the next. `tests/capabilities/test_compositions.py` does this on real records.

- **Morpho: ledger, hidden rate, interest, next ledger.** The ledger learns the hidden rate from six accruals, whose events state the average rate and the interest. Then it gets only what users did, and when, and calculates 482, 320 and 119 later accruals itself. The end states agree with a second node to the last unit. What users will do is given and not forecast.
- **Company loan: interest, hidden dates, debt, pledged coins, cash.** The levels in the contract give 185.7 and 189.0 coins for two moves that the company reported as 186 and 189. The time for a top-up is not in the filing, so `top_up_is_due` stays null.
- **Funds: route, cash, coins.** With the routes of nine funds, cash of twelve funds is between -8.89 and -3.83 billion dollars, although creations exceeded redemptions. Three known routes can be enough for the direction. GBTC, BRRR and BTC stay open.
