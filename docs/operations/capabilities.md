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
