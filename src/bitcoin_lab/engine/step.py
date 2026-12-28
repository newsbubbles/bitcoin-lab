"""One market day: the only place where a new ``MarketState`` is made from an old one."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, fields
from typing import NamedTuple

from bitcoin_lab.compat.arithmetic import total
from bitcoin_lab.compat.fdlibm import exp
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.domain.state import (
    OPEN_INTEREST_LIMITS_USD_M,
    PRICE_FLOOR_USD,
    Cohorts,
    DayInputs,
    MarketState,
    Snapshot,
)
from bitcoin_lab.engine import mechanisms as m


class Flow(NamedTuple):
    """Spot demand asked for on one day, before any limit. Positive buys."""

    label: str
    owner: str
    usd_m: float


@dataclass(frozen=True, slots=True)
class StepReceipt:
    """What happened in one day, and why. Diagnostics only: the next step does not read it."""

    inputs: DayInputs
    draws: tuple[float, float, float]
    opening_price_usd: float
    execution_price_usd: float
    issued_btc: float
    otc_btc: float
    deposit_btc: float
    rotated_btc: float
    flows: tuple[Flow, ...]
    clipped_usd_m: float
    """Executed minus requested net flow. Not zero when coins ran out."""
    net_spot_usd_m: float
    forced_exit_usd_m: float
    transfers: tuple[m.Transfer, ...]
    realized_cap_change_usd: float

    def __post_init__(self) -> None:
        for name in _RESULTS:
            if not math.isfinite(getattr(self, name)):
                raise LabError(
                    "NON_FINITE_RESULT",
                    f"receipt.{name}",
                    "The day's arithmetic did not give a finite number, so the day did not happen",
                    "Use smaller inputs, or start from a state inside the documented limits.",
                )


_RESULTS = tuple(f.name for f in fields(StepReceipt) if f.type == "float")


class StepResult(NamedTuple):
    snapshot: Snapshot
    receipt: StepReceipt


def _requested_flows(
    snapshot: Snapshot, inputs: DayInputs, issued: float, unit: float, noise_flow: float
) -> list[Flow]:
    q = snapshot.mechanism
    trend = q.feedback * snapshot.state.last_return * 1200
    return [
        Flow("ETF spot", "inst", inputs.etf_usd_m),
        Flow("Treasury spot", "inst", inputs.treasury_usd_m),
        Flow("OTC hedge / leakage", "active", inputs.otc_usd_m * q.otc_leak_pct / 100),
        Flow("Active-owner spot", "active", inputs.active_usd_m),
        Flow("Sticky-holder spot", "sticky", inputs.sticky_usd_m),
        Flow("Miner sales", "miner", -issued * q.miner_sell_pct / 100 / unit),
        Flow(
            "New derivative hedge proxy",
            "active",
            (inputs.long_usd_m - inputs.short_usd_m) * q.hedge_pct / 100,
        ),
        Flow("Expectation feedback", "active", trend + inputs.expectation_usd_m),
        Flow("Random flow", "active", noise_flow),
    ]


def step(snapshot: Snapshot, inputs: DayInputs) -> StepResult:
    """Advance one day. The given snapshot is not changed."""
    old, q = snapshot.state, snapshot.mechanism
    if inputs.day != old.day + 1:
        raise LabError(
            "TIME_ORDER",
            "inputs.day",
            f"The market is at day {old.day}, so the next inputs must be for day {old.day + 1}",
            "Send exactly one set of inputs for each day, in order.",
        )
    start = old.price_usd
    unit = 1e6 / start  # BTC bought by $1M at the opening price
    ledger = m.OwnerLedger(old.holdings_btc, old.cost_basis_usd)

    supply = m.new_supply(old.supply_btc, inputs.issuance_btc)
    issued = supply - old.supply_btc
    ledger.issue(issued, start)

    otc = m.clamp(inputs.otc_usd_m * unit, -ledger.holdings["inst"], ledger.holdings["sticky"])
    if otc > 0:
        ledger.move("sticky", "inst", otc, start)
    elif otc < 0:
        ledger.move("inst", "sticky", -otc, start)

    deposit = m.clamp(inputs.deposit_btc, -old.exchange_btc, supply - old.exchange_btc)
    exchange = old.exchange_btc + deposit

    open_interest, long_share = m.add_exposure(
        old.open_interest_usd_m, old.vulnerable_long_share, inputs.long_usd_m, inputs.short_usd_m
    )

    r1, rng = snapshot.rng.draw()
    r2, rng = rng.draw()
    r3, rng = rng.draw()
    noise_flow = ((r1 + r2 + r3) - 1.5) * q.noise * old.depth_usd_m
    flows = _requested_flows(snapshot, inputs, issued, unit, noise_flow)

    depth = m.next_depth(
        old.depth_usd_m,
        old.last_return,
        exchange,
        reference_depth=q.reference_depth_usd_m,
        reference_exchange_btc=q.reference_exchange_btc,
        liquidity_pct=q.liquidity_pct,
        refill_pct=q.refill_pct,
        fragility=q.fragility,
    )
    exits = m.forced_exits(
        total(f.usd_m for f in flows),
        depth,
        open_interest=open_interest,
        long_share=long_share,
        leverage=q.leverage,
        hedge_pct=q.hedge_pct,
    )
    open_interest = max(OPEN_INTEREST_LIMITS_USD_M[0], open_interest - exits.notional_usd_m)
    flows.append(Flow("Forced exits / hedge proxy", "active", exits.spot_flow_usd_m))

    requested: dict[str, float] = {}
    for flow in flows:
        requested[flow.owner] = requested.get(flow.owner, 0.0) + flow.usd_m * unit
    demand = m.feasible_demand(requested, ledger.holdings)
    net = total(demand.values()) / unit
    price = max(PRICE_FLOOR_USD, start * exp(m.log_impact(net, depth)))
    execution = (start + price) / 2
    for owner, btc in demand.items():
        if btc < 0:
            ledger.move(owner, "dealer", -btc, execution)
    for owner, btc in demand.items():
        if btc > 0:
            ledger.move("dealer", owner, btc, execution)
    rotated = ledger.rotate(inputs.rotation_btc, price)

    state = MarketState(
        day=old.day + 1,
        price_usd=price,
        realized_cap_usd=max(0.0, old.realized_cap_usd + ledger.repriced_usd),
        supply_btc=supply,
        holdings_btc=Cohorts(**ledger.holdings),
        cost_basis_usd=Cohorts(**ledger.basis),
        exchange_btc=exchange,
        depth_usd_m=depth,
        open_interest_usd_m=open_interest,
        vulnerable_long_share=m.long_share_after_exits(long_share, exits, old.open_interest_usd_m),
        last_return=price / start - 1,
    )
    receipt = StepReceipt(
        inputs=inputs,
        draws=(r1, r2, r3),
        opening_price_usd=start,
        execution_price_usd=execution,
        issued_btc=issued,
        otc_btc=otc,
        deposit_btc=deposit,
        rotated_btc=rotated,
        flows=tuple(flows),
        clipped_usd_m=net - total(f.usd_m for f in flows),
        net_spot_usd_m=net,
        forced_exit_usd_m=exits.notional_usd_m,
        transfers=tuple(ledger.transfers),
        realized_cap_change_usd=ledger.repriced_usd,
    )
    return StepResult(Snapshot(q, state, rng), receipt)


class Trajectory(NamedTuple):
    """A starting snapshot and every day after it."""

    start: Snapshot
    steps: tuple[StepResult, ...]

    @property
    def end(self) -> Snapshot:
        return self.steps[-1].snapshot if self.steps else self.start


def run(snapshot: Snapshot, schedule: Iterable[DayInputs]) -> Trajectory:
    """Apply one set of inputs per day. The same snapshot and schedule always give the same result."""
    steps, current = [], snapshot
    for inputs in schedule:
        result = step(current, inputs)
        steps.append(result)
        current = result.snapshot
    return Trajectory(snapshot, tuple(steps))
