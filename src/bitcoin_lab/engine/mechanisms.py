"""One function per mechanism. Each takes plain numbers and returns plain numbers.

The order of arithmetic inside each function is part of the ``legacy-0.4.0`` profile: changing it changes
the last bits of the result.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import NamedTuple

from bitcoin_lab.compat.arithmetic import total
from bitcoin_lab.compat.fdlibm import exp
from bitcoin_lab.domain.state import (
    DEPTH_LIMITS_USD_M,
    LONG_SHARE_LIMITS,
    MAX_SUPPLY_BTC,
    OPEN_INTEREST_LIMITS_USD_M,
    Cohorts,
)

MAX_DAILY_LOG_RETURN = 0.25


def clamp(value: float, low: float, high: float) -> float:
    return low if value <= low else high if value >= high else value


class Transfer(NamedTuple):
    """Coins that changed beneficial owner."""

    source: str
    target: str
    btc: float
    price_usd: float


class OwnerLedger:
    """Working copy of holdings and cost basis for one step. All ownership changes go through ``move``."""

    def __init__(self, holdings: Cohorts, basis: Cohorts) -> None:
        self.holdings = holdings._asdict()
        self.basis = basis._asdict()
        self.repriced_usd = 0.0
        self.transfers: list[Transfer] = []

    def issue(self, btc: float, price: float) -> None:
        """New coins go to miners at the opening price."""
        value, held = btc * price, self.holdings["miner"]
        self.repriced_usd = value
        self.basis["miner"] = (self.basis["miner"] * held + value) / ((held + btc) or 1)
        self.holdings["miner"] += btc

    def move(self, source: str, target: str, btc: float, price: float) -> None:
        """Move at most what the source holds. Realized cap changes by the coins' change in basis."""
        btc = clamp(btc, 0, self.holdings[source])
        old_basis, held = self.basis[source], self.holdings[target]
        self.holdings[source] -= btc
        self.holdings[target] += btc
        self.basis[target] = (self.basis[target] * held + price * btc) / (self.holdings[target] or 1)
        self.repriced_usd += btc * (price - old_basis)
        if btc:
            self.transfers.append(Transfer(source, target, btc, price))

    def rotate(self, requested_btc: float, price: float) -> float:
        """Sticky holders move coins between their own wallets: the coins reprice, the owner stays."""
        held = self.holdings["sticky"]
        rotated = clamp(requested_btc, 0, held)
        if held > 0:
            self.repriced_usd += rotated * (price - self.basis["sticky"])
            self.basis["sticky"] += (rotated / held) * (price - self.basis["sticky"])
        return rotated


def new_supply(supply: float, issuance: float) -> float:
    return supply + min(issuance, MAX_SUPPLY_BTC - supply)


def add_exposure(
    open_interest: float, long_share: float, new_long: float, new_short: float
) -> tuple[float, float]:
    """Matched open interest and the vulnerable long share after new futures demand."""
    open_interest = clamp(open_interest + (new_long + new_short) * 0.5, *OPEN_INTEREST_LIMITS_USD_M)
    long_share = clamp(
        long_share + (new_long - new_short) / (max(open_interest, 500) * 4), *LONG_SHARE_LIMITS
    )
    return open_interest, long_share


def next_depth(
    depth: float,
    last_return: float,
    exchange_btc: float,
    *,
    reference_depth: float,
    reference_exchange_btc: float,
    liquidity_pct: float,
    refill_pct: float,
    fragility: float,
) -> float:
    """Depth shrinks after a volatile day, then refills part of the way to its target."""
    custody = clamp(math.sqrt((exchange_btc + 250000) / (reference_exchange_btc + 250000)), 0.45, 1.8)
    target = reference_depth * liquidity_pct / 100 * custody
    stressed = depth * exp(-fragility * abs(last_return))
    return clamp(stressed + (target - stressed) * refill_pct / 100, *DEPTH_LIMITS_USD_M)


def log_impact(flow_usd_m: float, depth_usd_m: float) -> float:
    """Log return for a net flow. Depth is the money that moves the price by 1%."""
    return clamp(0.01 * flow_usd_m / depth_usd_m, -MAX_DAILY_LOG_RETURN, MAX_DAILY_LOG_RETURN)


class ForcedExit(NamedTuple):
    notional_usd_m: float
    spot_flow_usd_m: float


def forced_exits(
    open_flow: float,
    depth: float,
    *,
    open_interest: float,
    long_share: float,
    leverage: float,
    hedge_pct: float,
) -> ForcedExit:
    """Three rounds of: a move forces exits, and the hedged part of the exits adds to the move."""
    notional = spot = 0.0
    for _ in range(3):
        adverse = log_impact(open_flow + spot, depth)
        share = long_share if adverse < 0 else 1 - long_share
        ratio = clamp((abs(adverse) * leverage - 0.15) / 0.85, 0, 0.45)
        notional = open_interest * share * ratio
        spot = (-1 if adverse < 0 else 1) * notional * hedge_pct / 100
    return ForcedExit(notional, spot)


def feasible_demand(requested_btc: Mapping[str, float], holdings: Mapping[str, float]) -> dict[str, float]:
    """Cut sales to what each owner holds, then cut purchases to dealer stock plus today's sales."""
    demand = {owner: max(btc, -holdings[owner]) for owner, btc in requested_btc.items()}
    buys = total(v for v in demand.values() if v > 0)
    sells = -total(v for v in demand.values() if v < 0)
    scale = min(1, (holdings["dealer"] + sells) / buys) if buys > 0 else 1
    return {owner: btc * scale if btc > 0 else btc for owner, btc in demand.items()}


def long_share_after_exits(long_share: float, exits: ForcedExit, opening_open_interest: float) -> float:
    """Reads the direction from the hedged flow, so it is wrong when nothing is hedged. Audit B-1."""
    direction = -1 if exits.spot_flow_usd_m < 0 else 1
    change = direction * exits.notional_usd_m / (max(opening_open_interest, 1000) * 4)
    return clamp(long_share + change, 0.05, 0.95)
