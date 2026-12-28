"""Run the branch shapes of the Embody world proposal on the Lab alone.

    uv run python tools/world_branches.py

Prints the numbers used in docs/architecture/embody-world-proposal.md. Synthetic model only.
"""

import json
from dataclasses import replace

from bitcoin_lab.domain.parameters import DEFAULTS
from bitcoin_lab.domain.state import DayInputs, MarketState
from bitcoin_lab.engine.scenario import initialize
from bitcoin_lab.engine.step import step
from bitcoin_lab.receipts import step_receipt

DAYS, GATE, SEEDS = 30, 10, range(1, 201)
ISSUANCE_BTC = 450.0

# Name: (inputs on the gate day, settings from the first day, settings from the gate day)
Branch = tuple[dict[str, float], dict[str, float], dict[str, float]]
PURCHASE: Branch = ({"etf_usd_m": 500.0}, {}, {})
BRANCHES: dict[str, Branch] = {
    "A, B: no market action": ({}, {}, {}),
    "C: funded purchase": PURCHASE,
    "D: in kind": ({"otc_usd_m": 500.0}, {"otc_leak_pct": 0.0}, {}),
    "E: purchase, thinner market": ({"etf_usd_m": 500.0}, {}, {"reference_depth_usd_m": 275.0}),
}


def run(
    seed: int, branch: Branch, days: int = DAYS, measure: bool = False
) -> tuple[list[MarketState], list, int]:
    """States, random draws and, if asked, the largest answer an oracle would send."""
    on_gate, always, after_gate = branch
    snapshot = initialize({**DEFAULTS, "seed": seed})
    states, draws, largest = [], [], 0
    for day in range(1, days + 1):
        settings = {**always, **(after_gate if day >= GATE else {})}
        if settings:
            snapshot = replace(snapshot, mechanism=replace(snapshot.mechanism, **settings))
        inputs = DayInputs(day, issuance_btc=ISSUANCE_BTC, **(on_gate if day == GATE else {}))
        result = step(snapshot, inputs)
        if measure:
            parts = (result.snapshot.to_dict(), step_receipt(snapshot, result))
            largest = max(largest, sum(len(json.dumps(part)) for part in parts))
        snapshot = result.snapshot
        states.append(snapshot.state)
        draws.append(result.receipt.draws)
    return states, draws, largest


def percentiles(values: list[float]) -> str:
    ordered = sorted(values)
    return " / ".join(f"{ordered[round(len(ordered) * p)]:+.3%}" for p in (0.05, 0.5, 0.95))


def main() -> None:
    base, base_draws, _ = run(42, BRANCHES["A, B: no market action"])
    print(f"seed 42, {DAYS} days, gate on day {GATE}, against branch A")
    for name, branch in BRANCHES.items():
        states, draws, largest = run(42, branch, measure=True)
        price = states[GATE - 1].price_usd / base[GATE - 1].price_usd - 1
        coins = states[-1].holdings_btc.inst - base[-1].holdings_btc.inst
        same = "same" if draws == base_draws else "DIFFERENT"
        print(f"  {name:28} price {price:+.2%}  inst {coins:+,.0f} BTC  noise {same}  answer {largest} chars")
    effects, levels = [], []
    for seed in SEEDS:
        plain = run(seed, BRANCHES["A, B: no market action"], GATE)[0][-1].price_usd
        bought = run(seed, PURCHASE, GATE)[0][-1].price_usd
        effects.append(bought / plain - 1)
        levels.append(plain / DEFAULTS["price0"] - 1)
    print(f"{len(SEEDS)} seeds, 5th / 50th / 95th percentile on day {GATE}")
    print(f"  effect of C against its own baseline: {percentiles(effects)}")
    print(f"  price with no intervention, against the start: {percentiles(levels)}")
    huge = step(initialize(DEFAULTS), DayInputs(1, etf_usd_m=1e5)).receipt
    print(f"largest fill price / open: {huge.execution_price_usd / huge.opening_price_usd:.4f}")


if __name__ == "__main__":
    main()
