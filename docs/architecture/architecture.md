# Architecture

The package is a set of pure functions with thin adapters around them. Lower layers never import higher ones.

| Layer | Holds | May import |
|---|---|---|
| `compat` | Number, text, date and random rules that match the original | standard library |
| `data` | The published contracts as JSON files | standard library |
| `domain` | Parameters, presets, state, daily inputs, snapshots, checks, errors | `compat`, `data` |
| `engine` | One function per mechanism, the daily step, runs, state checks | `domain`, `compat` |
| `relationships` | Expression language, evaluation, inversion, composition, fitting | `domain`, `compat` |
| `research` | Scenarios, experiments, signals, forecasts, paper accounts | all above |
| `operations` | Schemas, registry, `execute_operation` | all above |
| `capabilities` | Exact calculations on real records, apart from the engine and the operations. See [the guide](../operations/capabilities.md) | `domain`, `compat`, `data` |
| `receipts` | Content digests and deterministic receipts | `engine`, `domain`, `compat` |
| `adapters` | Command line, HTTP, MCP | `operations`, `capabilities`, `receipts` |

Clocks, files, sockets and logging exist only in `adapters`.

## Seams for an outside world

```python
snapshot = initialize(parameters)  # mechanism settings + state + random position
result = step(snapshot, DayInputs(day=1, etf_usd_m=100.0))
result.snapshot  # the next snapshot; the old one is unchanged
result.receipt  # requested flows, transfers, forced exits, clipping
```

- `Mechanism` holds coefficients. `MarketState` holds the economic state. `DayInputs` holds what outside actors do on one day. `LegacyRng` holds the random position. A `Snapshot` is the first, second and fourth together, and it converts to and from JSON.
- Every field in `MarketState` is written by `engine.step` and nothing else.
- A fork is a second reference to the same snapshot, because snapshots cannot change.
- Inputs carry their day. A step refuses inputs for any other day.
- The original's scenarios are one input schedule: the same inputs every day, with a decaying shock.

## Compatibility profile

`legacy-0.4.0` fixes the order of operations, the random generator, its three draws per day, and the last bit of `exp` and `log`. A snapshot names its profile. A future profile with approved fixes would be a new name, so old results stay reproducible.

## One policy for bad values

- A missing value is an error or a declared default. It is never read as zero.
- A restored state must be possible as a whole, not only field by field. See [state and inputs](../semantics/state-and-inputs.md).
- One rule checks scenario parameters, for direct callers and for operations.
- NaN and infinity are refused at every entry. If a calculation produces one, it fails with a structured error.
- Booleans and text are never read as numbers.
- Results are not rounded. Only the original's own rounding (whole BTC for three sampled nuisance inputs) is kept.
- An error has a code, a field, a message, a hint and details.
