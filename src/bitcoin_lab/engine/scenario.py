"""The original Lab's scenarios: one parameter set, the same inputs every day, a decaying shock."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from bitcoin_lab.compat.fdlibm import exp
from bitcoin_lab.compat.rng import LegacyRng
from bitcoin_lab.domain.checks import integer
from bitcoin_lab.domain.parameters import check_parameters
from bitcoin_lab.domain.state import Cohorts, DayInputs, MarketState, Mechanism, Snapshot
from bitcoin_lab.engine.step import Trajectory, run

STARTING_SUPPLY_BTC = 20_129_417.0
STARTING_HOLDINGS_BTC = Cohorts(
    sticky=13_000_000.0, active=3_800_000.0, inst=2_400_000.0, miner=200_000.0, dealer=729_417.0
)
"""Assumed stocks from the original. They are not measured holdings."""


def initialize(parameters: Mapping[str, float]) -> Snapshot:
    """Day zero for a complete set of scenario parameters. An invalid set is refused."""
    q = check_parameters(parameters)
    exchange = q["ex0"] * 1e6
    mechanism = Mechanism(
        reference_depth_usd_m=q["depth"],
        reference_exchange_btc=exchange,
        liquidity_pct=q["liquidity"],
        refill_pct=q["refill"],
        fragility=q["fragility"],
        otc_leak_pct=q["leak"],
        miner_sell_pct=q["miner"],
        leverage=q["lev"],
        hedge_pct=q["hedge"],
        feedback=q["feedback"],
        noise=q["noise"],
    )
    basis = float(q["rc0"])
    state = MarketState(
        day=0,
        price_usd=float(q["price0"]),
        realized_cap_usd=STARTING_SUPPLY_BTC * basis,
        supply_btc=STARTING_SUPPLY_BTC,
        holdings_btc=STARTING_HOLDINGS_BTC,
        cost_basis_usd=Cohorts(basis, basis, basis, basis, basis),
        exchange_btc=exchange,
        depth_usd_m=float(q["depth"]),
        open_interest_usd_m=q["oi0"] * 1000,
        vulnerable_long_share=q["net0"] / 100,
        last_return=0.0,
    )
    return Snapshot(mechanism, state, LegacyRng.from_seed(int(q["seed"])))


def _inputs_for(parameters: Mapping[str, float], day: int) -> DayInputs:
    q = parameters
    return DayInputs(
        day=day,
        etf_usd_m=q["etf"],
        treasury_usd_m=q["treasury"],
        otc_usd_m=q["otc"],
        active_usd_m=q["retail"],
        sticky_usd_m=q["sticky"],
        expectation_usd_m=q["shock"] * exp(-(day - 1) / 5) * 6,
        long_usd_m=q["long"],
        short_usd_m=q["short"],
        issuance_btc=q["issuance"],
        deposit_btc=q["deposit"],
        rotation_btc=q["rotation"],
    )


def schedule(parameters: Mapping[str, float], days: int, first_day: int = 1) -> Iterator[DayInputs]:
    """The same inputs for each day, with the decaying shock. Checked before the first day is made."""
    checked = check_parameters(parameters)
    integer(days, "days", 0, code="INVALID_PARAMETERS")
    integer(first_day, "first_day", 1, code="INVALID_PARAMETERS")
    return (_inputs_for(checked, day) for day in range(first_day, first_day + days))


def simulate(parameters: Mapping[str, float], days: int | None = None) -> Trajectory:
    """Run a complete parameter set for ``days``, by default its own duration."""
    checked = check_parameters(parameters)
    return run(initialize(checked), schedule(checked, int(checked["days"]) if days is None else days))
