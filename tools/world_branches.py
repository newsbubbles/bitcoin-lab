"""Run the branch shapes of the Embody world proposal on the Lab alone.

    uv run python tools/world_branches.py

Prints the numbers used in docs/architecture/embody-world-proposal.md. Synthetic model only.
"""

import json
import random
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from types import MappingProxyType
from typing import NamedTuple

from bitcoin_lab.compat.rng import LegacyRng
from bitcoin_lab.domain.parameters import DEFAULTS, PARAMETERS
from bitcoin_lab.domain.state import Cohorts, DayInputs, MarketState, Snapshot
from bitcoin_lab.engine.scenario import initialize
from bitcoin_lab.engine.step import step
from bitcoin_lab.receipts import step_receipt

DAYS, GATE, STARTS = 30, 10, 200
ISSUANCE_BTC = 450.0
COHORTS = Cohorts._fields
NONE: Mapping[str, float] = MappingProxyType({})


class Branch(NamedTuple):
    on_gate: Mapping[str, float] = NONE
    """Inputs on the gate day."""
    always: Mapping[str, float] = NONE
    """Settings from the first day."""
    after_gate: Mapping[str, float] = NONE
    """Settings from the gate day."""


BUY = {"etf_usd_m": 500.0}
THIN = {"reference_depth_usd_m": 275.0}
NO_FLOW = {"noise": 0.0, "feedback": 0.0, "hedge_pct": 0.0, "miner_sell_pct": 0.0}
NOTHING = Branch()
PURCHASE = Branch(BUY)
BRANCHES = {
    "A, B: no market action": NOTHING,
    "C: funded purchase": PURCHASE,
    "C2: purchase, matching sale": Branch({**BUY, "sticky_usd_m": -500.0}),
    "D: in kind": Branch({"otc_usd_m": 500.0}, always={"otc_leak_pct": 0.0}),
    "E: purchase, thinner market": Branch(BUY, after_gate=THIN),
    "E0: thinner market only": Branch(after_gate=THIN),
}


class Run(NamedTuple):
    states: list[MarketState]
    draws: list[tuple[float, float, float]]
    largest: int
    """Characters in the largest answer an oracle would send, if measured."""


def run(branch: Branch, days: int = DAYS, start: int | LegacyRng = 42, measure: bool = False) -> Run:
    """One branch, from a Lab seed or from any position of the random generator."""
    seed = start if isinstance(start, int) else DEFAULTS["seed"]
    snapshot = initialize({**DEFAULTS, "seed": seed})
    if isinstance(start, LegacyRng):
        snapshot = replace(snapshot, rng=start)
    states, draws, largest = [], [], 0
    for day in range(1, days + 1):
        settings = {**branch.always, **(branch.after_gate if day >= GATE else {})}
        if settings:
            snapshot = replace(snapshot, mechanism=replace(snapshot.mechanism, **settings))
        inputs = DayInputs(day, issuance_btc=ISSUANCE_BTC, **(branch.on_gate if day == GATE else {}))
        result = step(snapshot, inputs)
        if measure:
            parts = (result.snapshot.to_dict(), step_receipt(snapshot, result))
            largest = max(largest, sum(len(json.dumps(part)) for part in parts))
        snapshot = result.snapshot
        states.append(snapshot.state)
        draws.append(result.receipt.draws)
    return Run(states, draws, largest)


def show_branches() -> None:
    runs = {name: run(branch, measure=True) for name, branch in BRANCHES.items()}
    base = runs["A, B: no market action"]
    print(f"Seed 42, gate on day {GATE}. Each value is the difference from branch A on the same day.")
    for day in (GATE, DAYS):
        was = base.states[day - 1]
        print(f"day {day}: branch, price, BTC of {', '.join(COHORTS)}, realized cap; then depth itself")
        for name, result in runs.items():
            now = result.states[day - 1]
            coins = (getattr(now.holdings_btc, c) - getattr(was.holdings_btc, c) for c in COHORTS)
            print(
                f"  {name:28} {now.price_usd / was.price_usd - 1:+.5%}",
                *(f"{0.0 if abs(c) < 5e-4 else c:+11,.1f}" for c in coins),
                f"{(now.realized_cap_usd - was.realized_cap_usd) / 1e6:+9.1f}M",
                f"depth {now.depth_usd_m:.1f}",
            )
    print("same random draws in every branch:", all(r.draws == base.draws for r in runs.values()))
    print("largest answer:", max(r.largest for r in runs.values()), "characters")


def show_thin_market_without_flow() -> None:
    """Depth must not move a price that has nothing pushing it."""
    plain, thin = Branch(always=NO_FLOW), Branch(always=NO_FLOW, after_gate=THIN)
    prices = [[s.price_usd for s in run(b).states] for b in (plain, thin)]
    print("thinner market with every flow at zero changes the price:", prices[0] != prices[1])


def percentiles(values: list[float]) -> str:
    ordered = sorted(values)
    return " / ".join(f"{ordered[round(len(ordered) * p)]:+.3%}" for p in (0.05, 0.5, 0.95))


def show_matched_nulls() -> None:
    """Positions come from SHA-256, because nearby Lab seeds start with nearly the same draw."""
    effects, levels = [], []
    for i in range(STARTS):
        start = LegacyRng(int.from_bytes(sha256(f"world-branches {i}".encode()).digest()[:4], "big"))
        plain = run(NOTHING, GATE, start).states[-1].price_usd
        effects.append(run(PURCHASE, GATE, start).states[-1].price_usd / plain - 1)
        levels.append(plain / DEFAULTS["price0"] - 1)
    print(f"{STARTS} random positions, 5th / 50th / 95th percentile on day {GATE}")
    print(f"  effect of C against its own baseline: {percentiles(effects)}")
    print(f"  price with no intervention, against the start: {percentiles(levels)}")


def show_seed_search() -> None:
    """How many whole-dollar closes give away the seed, if the other settings are known."""
    spec = PARAMETERS["seed"]
    seeds = range(int(spec.minimum), int(spec.maximum) + 1)
    paths = [tuple(round(s.price_usd) for s in run(NOTHING, 5, seed).states) for seed in seeds]
    unique = [list(Counter(path[:n] for path in paths).values()).count(1) for n in range(1, 6)]
    print(f"of {len(paths)} seeds, identified by the first 1 to 5 whole-dollar closes:", *unique)


def matching_sale_and_in_kind(
    settings: Mapping[str, float], flows: list[float]
) -> list[tuple[Snapshot, Snapshot]]:
    """C2 and D from the same start and the same background flow. One pair of snapshots a day."""
    sale = in_kind = initialize({**DEFAULTS, **settings})
    pairs = []
    for day, flow in enumerate(flows, start=1):
        usd = 500.0 if day == GATE else 0.0
        same = DayInputs(day, issuance_btc=ISSUANCE_BTC, active_usd_m=flow)
        sale = step(sale, replace(same, etf_usd_m=usd, sticky_usd_m=-usd)).snapshot
        in_kind = step(in_kind, replace(same, otc_usd_m=usd)).snapshot
        pairs.append((sale, in_kind))
    return pairs


def show_exact_equivalence() -> None:
    """The reviewer's counterexample: two different routes and no number in the Lab that tells them apart."""
    settings = {"price0": 45e3, "rc0": 45e3, "noise": 0, "miner": 0, "feedback": 0, "hedge": 0, "leak": 0}
    pairs = matching_sale_and_in_kind(settings, [0.0] * DAYS)
    print("C2 and D, flat price equal to every cost basis, whole snapshots equal on:", end=" ")
    print(sum(a == b for a, b in pairs), "of", len(pairs), "days")


def show_realized_cap_precision() -> None:
    """How often a rounded realized cap separates C2 from D when the opening book varies."""
    gaps = []
    for i in range(STARTS):
        draw = random.Random(int.from_bytes(sha256(f"world-branches cap {i}".encode()).digest(), "big"))
        settings = {
            "price0": draw.uniform(35e3, 65e3),
            "rc0": draw.uniform(30e3, 70e3),
            "depth": draw.uniform(350, 850),
            "noise": 0,
            "leak": 0,
        }
        a, b = matching_sale_and_in_kind(settings, [draw.uniform(-20, 20) for _ in range(GATE)])[-1]
        gaps.append((a.state.realized_cap_usd, b.state.realized_cap_usd))
    sizes = sorted(abs(a - b) / 1e6 for a, b in gaps)
    print(f"C2 and D in {STARTS} random opening books, realized cap on day {GATE}")
    print(f"  gap, $M: smallest {sizes[0]:.1f}, middle {sizes[STARTS // 2]:.1f}, largest {sizes[-1]:.1f}")
    print(f"  C2 is the higher one in {sum(a > b for a, b in gaps)}")
    for unit in (1, 10, 100, 1000):
        apart = [abs(a - b) / 1e6 for a, b in gaps if round(a / unit / 1e6) != round(b / unit / 1e6)]
        near = sum(size < unit for size in apart)
        print(f"  rounded to ${unit}M: {len(apart)} differ, {near} of them with a gap below the rounding")


def main() -> None:
    show_branches()
    show_thin_market_without_flow()
    show_matched_nulls()
    show_seed_search()
    show_exact_equivalence()
    show_realized_cap_precision()
    huge = step(initialize(DEFAULTS), DayInputs(1, etf_usd_m=1e5)).receipt
    print(f"largest fill price / open: {huge.execution_price_usd / huge.opening_price_usd:.4f}")


if __name__ == "__main__":
    main()
