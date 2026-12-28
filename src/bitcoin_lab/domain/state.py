"""Values that describe one market at one moment, and what outside actors do to it in one day.

All of them are immutable. Units are in the field names.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any, NamedTuple, Self

from bitcoin_lab.compat.rng import LegacyRng
from bitcoin_lab.domain.checks import exact_keys, failure, finite, integer
from bitcoin_lab.domain.parameters import PARAMETERS

PROFILE = "legacy-0.4.0"
SNAPSHOT_FORMAT = "bitcoin-lab/snapshot/1"
MAX_SUPPLY_BTC = 21_000_000.0
ROUNDING_BTC = 1e-5
"""The original's own allowance for rounding in the coin ledger."""
ROUNDING_REALIZED_CAP = 1e-9
"""Allowed gap, as a share, between realized cap and the sum of holdings times cost basis."""

# What the daily step can produce. A state outside these limits did not come from this profile.
PRICE_FLOOR_USD = 500.0
DEPTH_LIMITS_USD_M = (20.0, 15_000.0)
OPEN_INTEREST_LIMITS_USD_M = (100.0, 150_000.0)
LONG_SHARE_LIMITS = (0.05, 0.95)
RETURN_LIMITS = (-0.25, 0.3)
"""Slightly wider than one day's largest move, exp(-0.25) - 1 to exp(0.25) - 1."""

# The most an outside world may ask for in one day. Far above any real day, and far below overflow.
MAX_DAY_USD_M = 1e6
MAX_DAY_BTC = MAX_SUPPLY_BTC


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
        for name, minimum, maximum in _MECHANISM_LIMITS:
            object.__setattr__(self, name, finite(getattr(self, name), f"mechanism.{name}", minimum, maximum))


def _mechanism_limits(name: str, parameter: str, scale: float = 1.0) -> tuple[str, float, float]:
    spec = PARAMETERS[parameter]
    return name, spec.minimum * scale, spec.maximum * scale


_MECHANISM_LIMITS = (
    _mechanism_limits("reference_depth_usd_m", "depth"),
    _mechanism_limits("reference_exchange_btc", "ex0", 1e6),
    _mechanism_limits("liquidity_pct", "liquidity"),
    _mechanism_limits("refill_pct", "refill"),
    _mechanism_limits("fragility", "fragility"),
    _mechanism_limits("otc_leak_pct", "leak"),
    _mechanism_limits("miner_sell_pct", "miner"),
    _mechanism_limits("leverage", "lev"),
    _mechanism_limits("hedge_pct", "hedge"),
    _mechanism_limits("feedback", "feedback"),
    _mechanism_limits("noise", "noise"),
)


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
        integer(self.day, "state.day", 0)
        finite(self.price_usd, "state.price_usd", PRICE_FLOOR_USD)
        finite(self.realized_cap_usd, "state.realized_cap_usd", 0)
        finite(self.supply_btc, "state.supply_btc", 0, MAX_SUPPLY_BTC + ROUNDING_BTC)
        for group, amount in zip(Cohorts._fields, self.holdings_btc, strict=True):
            finite(amount, f"state.holdings_btc.{group}", -ROUNDING_BTC)
        for group, amount in zip(Cohorts._fields, self.cost_basis_usd, strict=True):
            finite(amount, f"state.cost_basis_usd.{group}", 0)
        finite(self.exchange_btc, "state.exchange_btc", 0, self.supply_btc + ROUNDING_BTC)
        finite(self.depth_usd_m, "state.depth_usd_m", *DEPTH_LIMITS_USD_M)
        finite(self.open_interest_usd_m, "state.open_interest_usd_m", *OPEN_INTEREST_LIMITS_USD_M)
        finite(self.vulnerable_long_share, "state.vulnerable_long_share", *LONG_SHARE_LIMITS)
        finite(self.last_return, "state.last_return", *RETURN_LIMITS)
        self._check_ledgers()

    def _check_ledgers(self) -> None:
        """Each field can be valid while the whole is impossible, so compare the fields too."""
        error = self.ledger_error_btc
        if not abs(error) <= ROUNDING_BTC:
            raise failure(
                "state.holdings_btc",
                f"Holdings add up to {error:+} BTC against supply_btc. They must be equal",
                "INCONSISTENT_STATE",
            )
        held = 0.0
        for amount, basis in zip(self.holdings_btc, self.cost_basis_usd, strict=True):
            held += amount * basis
        gap = self.realized_cap_usd - held
        if not abs(gap) <= ROUNDING_REALIZED_CAP * max(held, self.realized_cap_usd):
            raise failure(
                "state.realized_cap_usd",
                f"Realized cap is {gap:+} USD against holdings times cost basis. They must be equal",
                "INCONSISTENT_STATE",
            )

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
    step's receipt says by how much. One request can be at most ``MAX_DAY_USD_M`` or ``MAX_DAY_BTC``. The
    Lab has no cash, so the caller must check that a buyer can pay.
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
        integer(self.day, "inputs.day", 1)
        for name, minimum, maximum in _DAY_AMOUNTS:
            given = getattr(self, name)
            amount = finite(given, f"inputs.{name}", minimum, maximum)
            if amount is not given:
                object.__setattr__(self, name, amount)


def _day_limits(name: str) -> tuple[str, float, float]:
    most = MAX_DAY_BTC if name.endswith("_btc") else MAX_DAY_USD_M
    return name, 0.0 if name in ("issuance_btc", "rotation_btc") else -most, most


_DAY_AMOUNTS = tuple(_day_limits(f.name) for f in fields(DayInputs)[1:])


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
        top = exact_keys(value, ["format", "profile", "mechanism", "state", "rng_word"], "snapshot")
        if top["format"] != SNAPSHOT_FORMAT or top["profile"] != PROFILE:
            raise failure("snapshot.format", f"Expected format {SNAPSHOT_FORMAT} and profile {PROFILE}")
        mechanism = exact_keys(top["mechanism"], [f.name for f in fields(Mechanism)], "mechanism")
        state = exact_keys(top["state"], [f.name for f in fields(MarketState)], "state")
        for name in ("holdings_btc", "cost_basis_usd"):
            groups = exact_keys(state[name], list(Cohorts._fields), f"state.{name}")
            state[name] = Cohorts(**{k: finite(v, f"state.{name}.{k}") for k, v in groups.items()})
        for name, amount in state.items():
            if name not in ("day", "holdings_btc", "cost_basis_usd"):
                state[name] = finite(amount, f"state.{name}")
        word = integer(top["rng_word"], "rng_word", 0, 2**32 - 1)
        return cls(Mechanism(**mechanism), MarketState(**state), LegacyRng(word))
