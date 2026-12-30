"""The integer arithmetic of Morpho Blue and of its adaptive curve interest rate contract.

Every function rounds in the direction in which the contract rounds. Rates are per second, times 10**18.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

WAD = 10**18
YEAR = 365 * 24 * 60 * 60
MAX_TOTAL = 2**128 - 1
"""The contract stores each total in 128 bits."""
VIRTUAL_SHARES, VIRTUAL_ASSETS = 10**6, 1
MAX_FEE = WAD // 4

STEEPNESS = 4 * WAD
SPEED = 50 * WAD // YEAR
TARGET = 9 * WAD // 10
MIN_RATE, MAX_RATE = WAD // 1000 // YEAR, 2 * WAD // YEAR
"""Lowest and highest rate at target."""
MAX_BORROW_RATE = 4 * MAX_RATE
_LN2, _LN_WEI = 693147180559945309, -41446531673892822312
_EXP_LIMIT, _EXP_MOST = 93859467695000404319, 57716089161558943949701069502944508345128422502756744429568


def up(value: int, divisor: int) -> int:
    return -(-value // divisor)


def toward_zero(value: int, divisor: int) -> int:
    """Signed division in the contract cuts toward zero. Python's ``//`` goes down."""
    return -(-value // divisor) if value < 0 else value // divisor


def shares_down(assets: int, total_assets: int, total_shares: int) -> int:
    return assets * (total_shares + VIRTUAL_SHARES) // (total_assets + VIRTUAL_ASSETS)


def shares_up(assets: int, total_assets: int, total_shares: int) -> int:
    return up(assets * (total_shares + VIRTUAL_SHARES), total_assets + VIRTUAL_ASSETS)


def assets_down(shares: int, total_assets: int, total_shares: int) -> int:
    return shares * (total_assets + VIRTUAL_ASSETS) // (total_shares + VIRTUAL_SHARES)


def assets_up(shares: int, total_assets: int, total_shares: int) -> int:
    return up(shares * (total_assets + VIRTUAL_ASSETS), total_shares + VIRTUAL_SHARES)


@dataclass(frozen=True, slots=True)
class Market:
    """The stored totals. ``time`` is the last accrual, not the time of a reading."""

    time: int
    supply_assets: int
    supply_shares: int
    borrow_assets: int
    borrow_shares: int
    fee: int

    @property
    def utilization(self) -> int:
        return self.borrow_assets * WAD // self.supply_assets if self.supply_assets else 0


def interest_on(borrow_assets: int, rate: int, seconds: int) -> int:
    """The contract compounds with the first three terms of the series of exp(rate * seconds) - 1."""
    first = rate * seconds
    second = first * first // (2 * WAD)
    third = second * first // (3 * WAD)
    return borrow_assets * (first + second + third) // WAD


def accrue(market: Market, time: int, rate: int) -> tuple[Market, int, int]:
    """The market after an accrual, the interest, and the new shares of the fee recipient."""
    interest = interest_on(market.borrow_assets, rate, time - market.time)
    supply = market.supply_assets + interest
    fee = interest * market.fee // WAD
    fee_shares = shares_down(fee, supply - fee, market.supply_shares)
    after = replace(
        market,
        time=time,
        supply_assets=supply,
        borrow_assets=market.borrow_assets + interest,
        supply_shares=market.supply_shares + fee_shares,
    )
    return after, interest, fee_shares


def _exp(x: int) -> int:
    """The approximation of exp that the contract uses. It never falls when x rises."""
    if x < _LN_WEI:
        return 0
    if x >= _EXP_LIMIT:
        return _EXP_MOST
    half = _LN2 // 2
    q = toward_zero(x - half if x < 0 else x + half, _LN2)
    r = x - q * _LN2
    result = WAD + r + r * r // WAD // 2
    return result << q if q >= 0 else result >> -q


def _moved(start: int, change: int) -> int:
    return max(MIN_RATE, min(MAX_RATE, start * _exp(change) // WAD))


def curve(utilization: int, start: int, seconds: int) -> tuple[int, int]:
    """The average borrow rate since the last accrual, and the rate at target at the end.

    Both never fall when the utilization or the start value rises, because each step has that property.
    """
    error = toward_zero((utilization - TARGET) * WAD, WAD - TARGET if utilization > TARGET else TARGET)
    change = toward_zero(SPEED * error, WAD) * seconds
    if change == 0:
        average = end = start
    else:
        end = _moved(start, change)
        average = (start + end + 2 * _moved(start, toward_zero(change, 2))) // 4
    slope = WAD - WAD * WAD // STEEPNESS if error < 0 else STEEPNESS - WAD
    return (toward_zero(slope * error, WAD) + WAD) * average // WAD, end


def first_at_least(function: Callable[[int], int], goal: int, low: int, high: int) -> int:
    """The smallest x from ``low`` to ``high`` with function(x) >= goal, or high + 1.

    The function must never fall when x rises.
    """
    high += 1
    while low < high:
        middle = (low + high) // 2
        if function(middle) >= goal:
            high = middle
        else:
            low = middle + 1
    return low
