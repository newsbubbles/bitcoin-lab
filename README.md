# Bitcoin Systems Lab (Python)

A deterministic research instrument for reconstructing hidden state in Bitcoin market mechanisms. It is a port of [bitcoin-systems-lab](https://github.com/newsbubbles/bitcoin-systems-lab) 0.4.0 that can also be driven one day at a time by an outside world.

It is not a forecast and not a trading tool. Its coefficients are declared assumptions, not measured facts. Passing tests show that the port matches the original. They do not show that the model matches a market.

## Status

Work in progress. The original stays the reference until its owner accepts this port.

| Part | State |
|---|---|
| Audit of the original, with golden fixtures from commit `c4fe337` | Ready for review |
| Number, text, date and random rules (`compat`) | Matches every frozen case |
| Daily engine, snapshots and forks (`domain`, `engine`) | Matches all 531 frozen trajectories |
| Relationships and the 18 operations | Matches all 254 frozen calls and the 3 published contracts, character for character |
| Command line, HTTP and MCP | Not started. The `bitcoin-lab` command does not work yet. |
| Property tests, CI, parity report | Not started |

## Where to start a review

1. [`docs/audit/audit.md`](docs/audit/audit.md): bugs, model assumptions and possible extensions, kept apart. The port keeps every listed behaviour on purpose.
2. [`docs/migration/declared-differences.md`](docs/migration/declared-differences.md): the four places where the port differs. Each needs acceptance.
3. [`docs/architecture/architecture.md`](docs/architecture/architecture.md): layers and the seams for an outside world.
4. [`docs/migration/verification-matrix.md`](docs/migration/verification-matrix.md): what is compared, and how strictly. It lists the full plan, so some test files it names do not exist yet.
5. `src/bitcoin_lab/engine/step.py`: the only place where a new market state is made.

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
