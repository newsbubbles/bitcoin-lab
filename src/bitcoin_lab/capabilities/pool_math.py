"""Whole-number arithmetic of a Uniswap v3 pool, with the same rounding as the contract.

A price is the square root of token1 per token0, times 2**96, as a whole number. Down means that the price
falls: token0 goes in and token1 comes out. Up is the other way round.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right, insort
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from math import isqrt, log

Q96 = 1 << 96
MAX_WORD = (1 << 256) - 1
MAX_LIQUIDITY = (1 << 128) - 1
ANY_AMOUNT = (1 << 255) - 1
MAX_TICK = 887272
MIN_TICK = -MAX_TICK
MIN_PRICE = 4295128739
MAX_PRICE = 1461446703485210103287273052203988822378723970342
FEE_UNIT = 1_000_000
_WORD = 256
"""The contract looks for the next tick in groups of 256, and stops at the edge of each group."""


def up(value: int, divisor: int) -> int:
    return -(-value // divisor)


def _tick_factors() -> tuple[int, ...]:
    """2**128 times 1.0001 to the power -(2**k)/2, to the nearest whole number, for k from 0 to 19."""
    bits = 600
    power = isqrt((10_000 << (2 * bits)) // 10_001)
    factors = []
    for _ in range(20):
        factors.append((power + (1 << (bits - 129))) >> (bits - 128))
        power = (power * power) >> bits
    return tuple(factors)


_FACTORS = _tick_factors()


@lru_cache(maxsize=4096)
def price_at(tick: int) -> int:
    """The price at a tick, rounded up in the last step as the contract does."""
    if not MIN_TICK <= tick <= MAX_TICK:
        raise ValueError("The tick is out of range")
    ratio = 1 << 128
    for k, factor in enumerate(_FACTORS):
        if abs(tick) >> k & 1:
            ratio = (ratio * factor) >> 128
    if tick > 0:
        ratio = MAX_WORD // ratio
    return up(ratio, 1 << 32)


def tick_at(price: int) -> int:
    """The highest tick whose price is not above this one."""
    if not MIN_PRICE <= price < MAX_PRICE:
        raise ValueError("The price is out of range")
    tick = max(MIN_TICK, min(MAX_TICK - 1, int(2 * log(price / Q96) / log(1.0001))))
    while price_at(tick) > price:
        tick -= 1
    while price_at(tick + 1) <= price:
        tick += 1
    return tick


def token0_between(one: int, two: int, liquidity: int, *, round_up: bool) -> int:
    low, high = min(one, two), max(one, two)
    value, divisor = liquidity * Q96 * (high - low), low * high
    return up(value, divisor) if round_up else value // divisor


def token1_between(one: int, two: int, liquidity: int, *, round_up: bool) -> int:
    value = liquidity * abs(one - two)
    return up(value, Q96) if round_up else value // Q96


def _after_input(price: int, liquidity: int, amount: int, *, down: bool) -> int:
    if amount == 0:
        return price
    if not down:
        return price + amount * Q96 // liquidity
    whole, product = liquidity * Q96, amount * price
    if product + whole <= MAX_WORD:
        return up(whole * price, whole + product)
    return up(whole, whole // price + amount)


def _after_output(price: int, liquidity: int, amount: int, *, down: bool) -> int:
    if down:
        return price - up(amount * Q96, liquidity)
    whole, product = liquidity * Q96, amount * price
    if product > MAX_WORD:
        raise OverflowError("The contract refuses an amount this large")
    return up(whole * price, whole - product)


@dataclass(frozen=True, slots=True)
class Step:
    price: int
    paid: int
    """What went in, without the fee."""
    received: int
    fee: int


def step(price: int, target: int, liquidity: int, remaining: int, fee: int, *, exact_in: bool) -> Step:
    """One move with one liquidity, at most as far as the target."""
    down = price >= target
    coming, going = (token0_between, token1_between) if down else (token1_between, token0_between)
    if exact_in:
        usable = remaining * (FEE_UNIT - fee) // FEE_UNIT
        reached = usable >= coming(price, target, liquidity, round_up=True)
        after = target if reached else _after_input(price, liquidity, usable, down=down)
    else:
        reached = remaining >= going(price, target, liquidity, round_up=False)
        after = target if reached else _after_output(price, liquidity, remaining, down=down)
    paid = coming(price, after, liquidity, round_up=True)
    received = going(price, after, liquidity, round_up=False)
    if not exact_in:
        received = min(received, remaining)
    if exact_in and after != target:
        return Step(after, paid, received, remaining - paid)
    return Step(after, paid, received, up(paid * fee, FEE_UNIT - fee))


@dataclass(slots=True)
class TickMap:
    """Every tick with liquidity from ``low`` to ``high``. Nothing is known outside that part."""

    low: int
    high: int
    net: dict[int, int] = field(default_factory=dict)
    gross: dict[int, int] = field(default_factory=dict)
    _sorted: list[int] = field(default_factory=list)

    @classmethod
    def of(cls, low: int, high: int, ticks: Iterable[Mapping[str, int]]) -> TickMap:
        ticks = list(ticks)
        net = {t["tick"]: t["net"] for t in ticks}
        return cls(low, high, net, {t["tick"]: t["gross"] for t in ticks}, sorted(net))

    @property
    def ticks(self) -> list[int]:
        return list(self._sorted)

    def change(self, tick: int, gross: int, net: int) -> bool:
        """Add liquidity at a tick, or take it away. False if more is taken than there was."""
        if not self.low <= tick <= self.high:
            return True
        after = self.gross.get(tick, 0) + gross
        if after < 0:
            return False
        if after and tick not in self.gross:
            insort(self._sorted, tick)
        if after:
            self.gross[tick], self.net[tick] = after, self.net.get(tick, 0) + net
        elif tick in self.gross:
            del self.gross[tick], self.net[tick]
            self._sorted.pop(bisect_left(self._sorted, tick))
        return True

    def misfit(self, tick: int, liquidity: int) -> int | None:
        """The nearest tick whose positions cannot be, if this much liquidity is active at ``tick``.

        Every position that starts at a tick is active just above it, and every one that ends there is active
        just below it. So the active liquidity must cover them. Nothing can be said from outside the part.
        """
        if not self.low - 1 <= tick <= self.high:
            return None
        here = bisect_right(self._sorted, tick)
        for path, down in ((reversed(self._sorted[:here]), True), (self._sorted[here:], False)):
            active = liquidity
            for one in path:
                net = -self.net[one] if down else self.net[one]
                if active < (self.gross[one] - net) // 2 or active + net > MAX_LIQUIDITY:
                    return one
                active += net
        return None

    def next(self, tick: int, spacing: int, *, down: bool) -> int:
        """The next tick with liquidity, or the edge of the group if there is none before it."""
        slot = tick // spacing
        if down:
            edge = slot // _WORD * _WORD * spacing
            i = bisect_right(self._sorted, tick)
            found = self._sorted[i - 1] if i else edge
            return max(edge, found, MIN_TICK)
        edge = ((slot + 1) // _WORD * _WORD + _WORD - 1) * spacing
        i = bisect_right(self._sorted, tick)
        found = self._sorted[i] if i < len(self._sorted) else edge
        return min(edge, found, MAX_TICK)


@dataclass(frozen=True, slots=True)
class Pool:
    """Price, tick and active liquidity at one moment."""

    price: int
    tick: int
    liquidity: int


@dataclass(frozen=True, slots=True)
class Walk:
    after: Pool
    paid: int
    """What went in, with the fee."""
    received: int
    fee: int
    crossed: tuple[int, ...]
    inside: bool
    """False if the price left the known part of the tick map. Then nothing else here is reliable."""


def walk(
    pool: Pool, ticks: TickMap, terms: tuple[int, int], amount: int, *, exact_in: bool, limit: int
) -> Walk:
    """A whole swap. ``terms`` are the fee and the tick spacing. The limit gives the direction."""
    fee, spacing = terms
    down = limit < pool.price
    price, tick, liquidity = pool.price, pool.tick, pool.liquidity
    paid = received = fees = 0
    crossed: list[int] = []
    edge = price_at(ticks.low if down else ticks.high)
    while amount and price != limit:
        following = ticks.next(tick, spacing, down=down)
        at_tick = price_at(following)
        target = max(at_tick, limit) if down else min(at_tick, limit)
        move = step(price, target, liquidity, amount, fee, exact_in=exact_in)
        start, price = price, move.price
        paid, received, fees = paid + move.paid + move.fee, received + move.received, fees + move.fee
        amount -= move.paid + move.fee if exact_in else move.received
        if price < edge if down else price > edge:
            return Walk(Pool(price, tick, liquidity), paid, received, fees, tuple(crossed), inside=False)
        if price == at_tick:
            if following in ticks.net:
                crossed.append(following)
                liquidity += -ticks.net[following] if down else ticks.net[following]
            tick = following - 1 if down else following
        elif price != start:
            tick = tick_at(price)
    return Walk(Pool(price, tick, liquidity), paid, received, fees, tuple(crossed), inside=True)
