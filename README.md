# Bitcoin Systems Lab (Python)

A deterministic research instrument for reconstructing hidden state in Bitcoin market mechanisms. It is a port of [bitcoin-systems-lab](https://github.com/newsbubbles/bitcoin-systems-lab) 0.4.0 that can also be driven one day at a time by an outside world.

It is not a forecast and not a trading tool. Its coefficients are declared assumptions, not measured facts. Passing tests show that the port matches the original. They do not show that the model matches a market.

## Status

Ready for review. The original stays the reference until its owner accepts this port.

| Part | State |
|---|---|
| Audit of the original, with golden fixtures from commit `c4fe337` | Done |
| Daily engine, snapshots and forks | Matches all 531 frozen trajectories |
| Relationships and the 18 operations | Matches all 254 frozen calls, and 40,000 fresh random calls |
| Command line, HTTP and MCP | Match the original's 34 frozen exchanges |
| Property tests, CI on Linux, Windows and macOS | Done |
| Fixes for the original's defects | None made. They wait for the owner's decision. |
| Calculations on real records (funds, miners, company loans, trading pools, Morpho loan markets) | Apart from the 18 operations, each with its own evidence. See [the guide](docs/operations/capabilities.md) |
| An outside world that uses the Lab | Version 1, in its own repository: [bitcoin-lab-world](https://github.com/newsbubbles/bitcoin-lab-world) |

## Where to start a review

1. [`docs/migration/parity-report.md`](docs/migration/parity-report.md): what matches, and what that does not show.
2. [`docs/audit/audit.md`](docs/audit/audit.md): bugs, model assumptions and possible extensions, kept apart. The port keeps every listed behaviour on purpose.
3. [`docs/migration/declared-differences.md`](docs/migration/declared-differences.md): the five places where the port differs. Each needs acceptance.
4. [`docs/architecture/architecture.md`](docs/architecture/architecture.md): layers and the seams for an outside world.
5. [`docs/semantics/state-and-inputs.md`](docs/semantics/state-and-inputs.md): what each number means, its limits and the refusals.
6. [`docs/reviews/`](docs/reviews/): answers to reviews.
7. [`docs/architecture/embody-world-proposal.md`](docs/architecture/embody-world-proposal.md): the design of the Embody world. Version 1 is built in [bitcoin-lab-world](https://github.com/newsbubbles/bitcoin-lab-world).
8. `src/bitcoin_lab/engine/step.py`: the only place where a new market state is made.

## Run it

Python 3.11 or later, no runtime dependencies. With [uv](https://docs.astral.sh/uv/):

```
uv sync
uv run pytest -n 6
```

```python
from bitcoin_lab.domain.parameters import DEFAULTS
from bitcoin_lab.domain.state import DayInputs
from bitcoin_lab.engine.scenario import initialize, simulate
from bitcoin_lab.engine.step import step

path = simulate({**DEFAULTS, "etf": 200.0}, days=30)  # one of the original's scenarios
print(path.end.state.price_usd)

start = initialize(DEFAULTS)  # or drive it day by day
day_one = step(start, DayInputs(day=1, etf_usd_m=100.0))
print(day_one.snapshot.state.price_usd, day_one.receipt.flows)
```

```
uv run bitcoin-lab run_scenario '{"scenario":{"preset":"capitulation"}}'
uv run bitcoin-lab serve    # HTTP, this machine only
uv run bitcoin-lab mcp      # MCP over standard input and output
```

```
uv run bitcoin-lab capabilities    # calculations on real records, apart from the operations above
```

[Running the Lab](docs/operations/running.md) has the client settings, limits and speed. The [migration map](docs/migration/migration-map.md) shows where each part of the original went.
