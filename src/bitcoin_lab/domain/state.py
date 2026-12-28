"""Values that describe one market at one moment, and what outside actors do to it in one day.

All of them are immutable. Units are in the field names.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import Any, NamedTuple, Self

from bitcoin_lab.compat.rng import LegacyRng
from bitcoin_lab.domain.errors import LabError

PROFILE = "legacy-0.4.0"
SNAPSHOT_FORMAT = "bitcoin-lab/snapshot/1"
MAX_SUPPLY_BTC = 21_000_000.0
MAX_DAY = 2**53
"""Past this, JSON readers can no longer tell neighbouring integers apart."""
ROUNDING_BTC = 1e-5
"""The original's own allowance for rounding in the coin ledger."""


def _fail(field: str, message: str, code: str = "INVALID_STATE") -> LabError:
    return LabError(code, field, message, "Correct this field. Missing data is never read as zero.")


def finite(value: object, field: str, minimum: float = -math.inf, maximum: float = math.inf) -> float:
    """Read a number strictly: no booleans, no text, no NaN, no infinity."""
    if type(value) is float and minimum <= value <= maximum and value - value == 0:
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _fail(field, "Expected a number")
    try:
        number = float(value)
    except OverflowError:
        number = math.inf
    if not math.isfinite(number):
        raise _fail(field, "Expected a finite number")
    if not minimum <= number <= maximum:
        raise _fail(field, f"Expected a number from {minimum} to {maximum}")
    return number


def _integer(value: object, field: str, minimum: int, maximum: int = MAX_DAY) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise _fail(field, f"Expected an integer from {minimum} to {maximum}")
    return value


def _exact_keys(value: object, names: list[str], field: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise _fail(field, "Expected an object")
    missing, unknown = [n for n in names if n not in value], [k for k in value if k not in names]
    if missing or unknown:
        raise _fail(field, f"Missing fields {missing}, unknown fields {unknown}")
    return dict(value)


class Cohorts(NamedTuple):
    """One number per beneficial-owner group."""

    sticky: float
    active: float
    inst: float
    miner: float
    dealer: float


@dataclass(frozen=True, slots=True)
class Mechanism:
    """How the market responds. These are declared assumptions, not measured facts."""

    reference_depth_usd_m: float
    reference_exchange_btc: float
    liquidity_pct: float
    refill_pct: float
    fragility: float
    otc_leak_pct: float
    miner_sell_pct: float
    leverage: float
    hedge_pct: float
    feedback: float
    noise: float

    def __post_init__(self) -> None:
        for name in ("refill_pct", "otc_leak_pct", "miner_sell_pct", "hedge_pct"):
            object.__setattr__(self, name, finite(getattr(self, name), name, 0, 100))
        for name in ("reference_exchange_btc", "liquidity_pct", "fragility", "leverage", "noise"):
            object.__setattr__(self, name, finite(getattr(self, name), name, 0))
        for name in ("reference_depth_usd_m", "feedback"):
            object.__setattr__(self, name, finite(getattr(self, name), name))


@dataclass(frozen=True, slots=True)
class MarketState:
    """The whole economic state. Only ``engine.step`` makes a new one from an old one."""

    day: int
    price_usd: float
    realized_cap_usd: float
    supply_btc: float
    holdings_btc: Cohorts
    cost_basis_usd: Cohorts
    exchange_btc: float
    depth_usd_m: float
    open_interest_usd_m: float
    vulnerable_long_share: float
    last_return: float

    def __post_init__(self) -> None:
        _integer(self.day, "state.day", 0)
        finite(self.price_usd, "state.price_usd", 1e-9)
        finite(self.realized_cap_usd, "state.realized_cap_usd", 0)
        finite(self.supply_btc, "state.supply_btc", 0, MAX_SUPPLY_BTC + ROUNDING_BTC)
        for group, amount in zip(Cohorts._fields, self.holdings_btc, strict=True):
            finite(amount, f"state.holdings_btc.{group}", -ROUNDING_BTC)
        for group, amount in zip(Cohorts._fields, self.cost_basis_usd, strict=True):
            finite(amount, f"state.cost_basis_usd.{group}")
        finite(self.exchange_btc, "state.exchange_btc", 0, self.supply_btc + ROUNDING_BTC)
        finite(self.depth_usd_m, "state.depth_usd_m", 1e-9)
        finite(self.open_interest_usd_m, "state.open_interest_usd_m", 0)
        finite(self.vulnerable_long_share, "state.vulnerable_long_share", 0, 1)
        finite(self.last_return, "state.last_return", -1)

    @property
    def ledger_error_btc(self) -> float:
        """Coins held minus coins issued. Zero apart from rounding."""
        total = 0.0
        for amount in self.holdings_btc:
            total += amount
        return total - self.supply_btc


@dataclass(frozen=True, slots=True)
class DayInputs:
    """What outside actors ask for on one day.

    A positive spot amount buys and a negative one sells. ``otc_usd_m`` moves coins from sticky holders
    to institutions, and ``deposit_btc`` moves custody only. Requests can be cut by available coins; the
    step's receipt says by how much. The Lab has no cash, so the caller must check that a buyer can pay.
    """

    day: int
    etf_usd_m: float = 0.0
    treasury_usd_m: float = 0.0
    otc_usd_m: float = 0.0
    active_usd_m: float = 0.0
    sticky_usd_m: float = 0.0
    expectation_usd_m: float = 0.0
    long_usd_m: float = 0.0
    short_usd_m: float = 0.0
    issuance_btc: float = 0.0
    deposit_btc: float = 0.0
    rotation_btc: float = 0.0

    def __post_init__(self) -> None:
        _integer(self.day, "inputs.day", 1)
        for name, minimum in _DAY_AMOUNTS:
            given = getattr(self, name)
            amount = finite(given, f"inputs.{name}", minimum)
            if amount is not given:
                object.__setattr__(self, name, amount)


_DAY_AMOUNTS = tuple(
    (f.name, 0.0 if f.name in ("issuance_btc", "rotation_btc") else -math.inf) for f in fields(DayInputs)[1:]
)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything needed to continue a market exactly: settings, state and random position."""

    mechanism: Mechanism
    state: MarketState
    rng: LegacyRng

    def to_dict(self) -> dict[str, Any]:
        state = {f.name: getattr(self.state, f.name) for f in fields(self.state)}
        state["holdings_btc"] = self.state.holdings_btc._asdict()
        state["cost_basis_usd"] = self.state.cost_basis_usd._asdict()
        return {
            "format": SNAPSHOT_FORMAT,
            "profile": PROFILE,
            "mechanism": {f.name: getattr(self.mechanism, f.name) for f in fields(self.mechanism)},
            "state": state,
            "rng_word": self.rng.word,
        }

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Read a snapshot strictly. Every field must be present and valid."""
        top = _exact_keys(value, ["format", "profile", "mechanism", "state", "rng_word"], "snapshot")
        if top["format"] != SNAPSHOT_FORMAT or top["profile"] != PROFILE:
            raise _fail("snapshot.format", f"Expected format {SNAPSHOT_FORMAT} and profile {PROFILE}")
        mechanism = _exact_keys(top["mechanism"], [f.name for f in fields(Mechanism)], "mechanism")
        state = _exact_keys(top["state"], [f.name for f in fields(MarketState)], "state")
        for name in ("holdings_btc", "cost_basis_usd"):
            groups = _exact_keys(state[name], list(Cohorts._fields), f"state.{name}")
            state[name] = Cohorts(**{k: finite(v, f"state.{name}.{k}") for k, v in groups.items()})
        for name, amount in state.items():
            if name not in ("day", "holdings_btc", "cost_basis_usd"):
                state[name] = finite(amount, f"state.{name}")
        word = _integer(top["rng_word"], "rng_word", 0, 2**32 - 1)
        return cls(Mechanism(**mechanism), MarketState(**state), LegacyRng(word))
