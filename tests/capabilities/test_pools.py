"""Boundaries and made-up histories of the pools. Made-up data proves the arithmetic, not the accuracy."""

import itertools
from fractions import Fraction
from typing import Any

import pytest
from helpers import CLOCKS, answer, change, ends, refused
from hypothesis import given, settings
from hypothesis import strategies as st

from bitcoin_lab.capabilities.pool_math import (
    ANY_AMOUNT,
    MAX_PRICE,
    MAX_TICK,
    MIN_PRICE,
    MIN_TICK,
    Q96,
    Pool,
    TickMap,
    price_at,
    tick_at,
    token0_between,
    token1_between,
    walk,
)
from bitcoin_lab.domain.errors import LabError

Json = dict[str, Any]
POOL: Json = {**CLOCKS, "chain": "ethereum", "pool": "a made-up pool", "fee": 3000, "tick_spacing": 60}


class Market:
    """A pool that records its own events, as a chain would."""

    def __init__(self, tick: int, fee: int, spacing: int) -> None:
        self.terms = (fee, spacing)
        self.pool = Pool(price_at(tick) + 1, tick, 0)
        self.ticks = TickMap.of(MIN_TICK, MAX_TICK, [])
        self.events: list[Json] = []
        self.states: list[tuple[Pool, list[int]]] = []
        self.anchor: Json = {}

    def add(self, low: int, high: int, size: int) -> None:
        now, inside = self.pool, low <= self.pool.tick < high
        mid = now.price if inside else price_at(low) if now.tick < low else price_at(high)
        up = size > 0
        self.note(
            "mint" if up else "burn",
            from_tick=low,
            to_tick=high,
            liquidity=str(abs(size)),
            amount0=str(token0_between(mid, price_at(high), abs(size), round_up=up)),
            amount1=str(token1_between(price_at(low), mid, abs(size), round_up=up)),
        )
        self.ticks.change(low, abs(size) if up else size, size)
        self.ticks.change(high, abs(size) if up else size, -size)
        self.pool = Pool(now.price, now.tick, now.liquidity + (size if inside else 0))

    def trade(self, amount: int, *, down: bool, exact_in: bool, limit: int | None = None) -> None:
        before = self.pool
        far = limit or (MIN_PRICE + 1 if down else MAX_PRICE - 1)
        found = walk(before, self.ticks, self.terms, amount, exact_in=exact_in, limit=far)
        self.pool = after = found.after
        coming, going = str(found.paid), str(-found.received)
        self.note(
            "swap",
            amount0=coming if down else going,
            amount1=going if down else coming,
            price=str(after.price),
            tick=after.tick,
            liquidity=str(after.liquidity),
        )
        low, high = sorted((before.price, after.price))
        passed = [t for t in self.ticks.ticks if low < price_at(t) < high]
        self.states[-1] = (before, passed[::-1] if down else passed)

    def note(self, kind: str, **values: Any) -> None:
        n = len(self.events)
        self.events.append({"kind": kind, "block": 101 + n // 3, "log": n, **values})
        self.states.append((self.pool, []))

    def state(self, block: int) -> Json:
        return {
            **self.end(block),
            "ticks_from": MIN_TICK,
            "ticks_to": MAX_TICK,
            "ticks": [
                {"tick": str(t), "gross": str(self.ticks.gross[t]), "net": str(self.ticks.net[t])}
                for t in self.ticks.ticks
            ],
        }

    def end(self, block: int) -> Json:
        now = self.pool
        return {"block": block, "price": str(now.price), "tick": now.tick, "liquidity": str(now.liquidity)}

    def open(self) -> None:
        """Forget the past: the history starts here."""
        self.anchor, self.events, self.states = self.state(100), [], []

    def call(self) -> Json:
        last = 101 + len(self.events) // 3
        return {
            **POOL,
            "fee": self.terms[0],
            "tick_spacing": self.terms[1],
            "anchor": self.anchor,
            "history": {"from_block": 101, "to_block": last, "complete_because": "we made them"},
            "events": self.events,
            "terminal": self.end(last),
        }


def small_market() -> Market:
    """Two positions around a price, then a trade each way, a mint, a trade through a tick, and a burn."""
    market = Market(10, 3000, 60)
    market.add(-6000, 6000, 10**18)
    market.add(-60, 60, 5 * 10**18)
    market.open()
    market.trade(10**15, down=True, exact_in=True)
    market.trade(10**15, down=False, exact_in=False)
    market.add(-120, 0, 10**18)
    market.trade(10**17, down=True, exact_in=True)
    market.add(-60, 60, -5 * 10**18)
    market.trade(ANY_AMOUNT, down=False, exact_in=True, limit=price_at(60))
    return market


@st.composite
def markets(draw: st.DrawFn) -> Market:
    spacing = draw(st.sampled_from([1, 10, 60, 200]))
    market = Market(
        draw(st.integers(-300, 300)) * 7, draw(st.sampled_from([0, 100, 500, 3000, 10000])), spacing
    )
    sizes = st.one_of(st.integers(1, 1000), st.integers(10**6, 10**12), st.integers(10**15, 10**24))
    edge = MAX_TICK // spacing * spacing
    market.add(-edge, edge, draw(sizes))
    slots = st.integers(-3000 // spacing, 3000 // spacing)

    def position() -> tuple[int, int]:
        low, high = sorted(draw(st.lists(slots, min_size=2, max_size=2, unique=True)))
        return low * spacing, high * spacing

    held = []
    for _ in range(draw(st.integers(0, 4))):
        held.append((*position(), draw(sizes)))
        market.add(*held[-1])
    market.open()
    for _ in range(draw(st.integers(1, 7))):
        kind = draw(st.sampled_from(["swap", "swap", "swap", "limit", "mint", "burn"]))
        down = draw(st.booleans())
        if kind == "mint":
            held.append((*position(), draw(sizes)))
            market.add(*held[-1])
        elif kind == "burn" and held:
            low, high, size = held.pop()
            market.add(low, high, -size)
        elif kind == "limit":
            tick = max(-9000, min(9000, market.pool.tick)) + (-1 if down else 1) * draw(st.integers(2, 900))
            limit = price_at(tick) + draw(st.integers(0, 1))
            if (limit < market.pool.price) == down and limit != market.pool.price:
                market.trade(ANY_AMOUNT, down=down, exact_in=True, limit=limit)
        else:
            amount = max(
                1, market.pool.liquidity * draw(st.integers(1, 1000)) // draw(st.integers(2000, 10**6))
            )
            limit = price_at(-20_000 if down else 20_000)
            if (limit < market.pool.price) == down:
                exact_in = draw(st.booleans())
                market.trade(amount, down=down, exact_in=exact_in, limit=limit)
    return market


def inverse(market: Market, i: int, *, listed: bool = True) -> Json:
    """Arguments that say everything about one trade except the liquidity."""
    event, (before, passed) = market.events[i], market.states[i]
    down = int(event["price"]) < before.price
    coming, going = ("amount0", "amount1") if down else ("amount1", "amount0")
    call = {
        **POOL,
        "fee": market.terms[0],
        "tick_spacing": market.terms[1],
        "direction": "token0_in" if down else "token1_in",
        "amount_in": event[coming],
        "amount_out": event[going].removeprefix("-"),
        "price_before": str(before.price),
        "price_after": event["price"],
    }
    return {**call, "crossed_ticks": passed} if listed else call


# The arithmetic


def test_prices_at_the_ends_are_the_limits_of_the_contract() -> None:
    assert (price_at(MIN_TICK), price_at(MAX_TICK), price_at(0)) == (MIN_PRICE, MAX_PRICE, Q96)


@given(st.integers(MIN_TICK, MAX_TICK - 1))
def test_tick_and_price_fit_together(tick: int) -> None:
    price = price_at(tick)
    assert tick_at(price) == tick
    assert price == MIN_PRICE or tick_at(price - 1) == tick - 1
    exact = Fraction(price * price, Q96 * Q96) / Fraction(10_001, 10_000) ** tick if abs(tick) < 3000 else 1
    assert abs(exact - 1) < Fraction(1, 10**20)


# Replay


@settings(deadline=None, max_examples=150)
@given(markets())
def test_replay_gives_the_state_of_any_made_up_history(market: Market) -> None:
    result = answer("pool_replay", market.call())
    assert set(result["residual"].values()) == {"0"}
    assert result["coverage"]["swaps_by_way"]["event_only"] == "0"
    assert result["output"]["ticks"] == market.state(0)["ticks"]


def test_a_made_up_history_by_hand() -> None:
    result = answer("pool_replay", small_market().call())
    assert result["coverage"] == {
        "anchor_block": "100",
        "blocks_since_anchor": "3",
        "positions_recalculated": "2",
        "swaps_recalculated": "4",
        "swaps_by_way": {"exact_in": "2", "exact_out": "1", "price_limit": "1", "event_only": "0"},
        "ticks_crossed": result["coverage"]["ticks_crossed"],
    }
    assert int(result["coverage"]["ticks_crossed"]) >= 3
    assert set(result["residual"].values()) == {"0"}


def test_every_damaged_history_is_refused_or_shown() -> None:
    call = small_market().call()
    events = call["events"]
    for i in range(len(events)):
        without = {**call, "events": events[:i] + events[i + 1 :]}
        if i == len(events) - 1:
            assert answer("pool_replay", without)["residual"]["price"] != "0"
        else:
            assert refused("pool_replay", without).code == "INCONSISTENT"
        twice = {**call, "events": [*events[: i + 1], events[i], *events[i + 1 :]]}
        assert refused("pool_replay", twice).code == "DUPLICATE"
        if i:
            turned = {**call, "events": [*events[: i - 1], events[i], events[i - 1], *events[i + 1 :]]}
            assert refused("pool_replay", turned).code == "CLOCK_MISMATCH"
            numbered = [{**e, "block": 101, "log": n} for n, e in enumerate(turned["events"])]
            if i == 2:  # A mint away from the price. It can change places with the trade before it.
                assert set(answer("pool_replay", {**call, "events": numbered})["residual"].values()) == {"0"}
            else:
                assert refused("pool_replay", {**call, "events": numbered}).code == "INCONSISTENT"


@pytest.mark.parametrize(
    ("path", "value", "code", "field"),
    [
        ("history.from_block", 102, "CLOCK_MISMATCH", "$.history.from_block"),
        ("terminal.block", 102, "CLOCK_MISMATCH", "$.terminal.block"),
        ("events.0.block", 100, "CLOCK_MISMATCH", "$.events[0]"),
        ("events.0.price", str(Q96), "INCONSISTENT", "$.events[0]"),
        ("events.2.liquidity", "1000000000000001000", "INCONSISTENT", "$.events[2]"),
        ("events.2.from_tick", -119, "INCONSISTENT", "$.events[2].from_tick"),
        ("fee", 500, "INCONSISTENT", "$.events[0]"),
        ("anchor.tick", 11, "INCONSISTENT", "$.anchor.tick"),
        ("anchor.liquidity", "5", "INCONSISTENT", "$.anchor.liquidity"),
        ("anchor.ticks.1.tick", -6000, "DUPLICATE", "$.anchor.ticks[1]"),
        ("anchor.ticks.1.tick", -61, "INCONSISTENT", "$.anchor.ticks[1].tick"),
        ("anchor.ticks.1.net", "4999999999999999999", "INCONSISTENT", "$.anchor.ticks[1].net"),
        ("anchor.ticks_to", -6060, "INCONSISTENT", "$.anchor.ticks[0].tick"),
        ("anchor.price", True, "INVALID_INPUT", "$.anchor.price"),
        ("anchor.price", None, "INVALID_INPUT", "$.anchor.price"),
    ],
)
def test_replay_refusals(path: str, value: Any, code: str, field: str) -> None:
    error = refused("pool_replay", change(small_market().call(), path, value))
    assert (error.code, error.field) == (code, field)


def test_trades_outside_the_known_ticks_are_named_not_calculated() -> None:
    call = small_market().call()
    near = {"ticks_from": -60, "ticks_to": 60}
    kept = [t for t in call["anchor"]["ticks"] if abs(int(t["tick"])) <= 60]
    result = answer("pool_replay", {**call, "anchor": {**call["anchor"], **near, "ticks": kept}})
    assert result["coverage"]["swaps_by_way"]["event_only"] == "2"
    assert "2 swaps left the known part" in result["unresolved"][0]


def test_more_cannot_be_burned_than_there_was() -> None:
    market = small_market()
    call = market.call()
    burn = {**call["events"][2], "kind": "burn", "block": 101, "log": 0}
    empty = {**call, "events": [burn], "terminal": None, "history": {**call["history"], "to_block": 101}}
    del empty["terminal"]
    assert refused("pool_replay", empty).code == "INCONSISTENT"


def test_an_empty_history_gives_the_anchor() -> None:
    call = small_market().call()
    history = {**call["history"], "to_block": 100}
    result = answer("pool_replay", {**call, "events": [], "history": history, "terminal": end_of(call)})
    assert result["output"]["price"] == call["anchor"]["price"]
    assert set(result["residual"].values()) == {"0"}


def end_of(call: Json) -> Json:
    return {k: call["anchor"][k] for k in ("block", "price", "tick", "liquidity")}


# Hidden liquidity


@settings(deadline=None, max_examples=200)
@given(markets())
def test_the_range_always_holds_the_true_liquidity(market: Market) -> None:
    for i, event in enumerate(market.events):
        before, passed = market.states[i]
        if event["kind"] != "swap" or int(event["price"]) == before.price or len(passed) > 6:
            continue
        up, start = int(event["price"]) > before.price, tick_at(before.price)
        on_tick = start % market.terms[1] == 0 and price_at(start) == before.price
        first = before.liquidity
        if on_tick and before.tick == (start - 1 if up else start):  # It crosses this tick before it trades.
            net = net_of(market, i, start)
            first += net if up else -net
        true = [first]
        for tick in passed:
            net = net_of(market, i, tick)
            true.append(true[-1] + (net if up else -net))
        if on_tick:
            wrong = {**inverse(market, i), "liquidity_before": str(before.liquidity)}
            assert refused("pool_segment_liquidity", wrong).code == "UNIDENTIFIED"
        for more in ({},) if on_tick else ({}, {"liquidity_before": str(before.liquidity)}):
            found = answer("pool_segment_liquidity", {**inverse(market, i), **more})["output"]["segments"]
            assert len(found) == len(true)
            for segment, size in zip(found, true, strict=True):
                low, high = ends(segment["liquidity"])
                assert low <= size <= high


def net_of(market: Market, i: int, tick: int) -> int:
    """Net liquidity of a tick just before event ``i``."""
    net = {int(t["tick"]): int(t["net"]) for t in market.anchor["ticks"]}
    for event in market.events[:i]:
        if event["kind"] != "swap":
            size = int(event["liquidity"]) * (1 if event["kind"] == "mint" else -1)
            net[event["from_tick"]] = net.get(event["from_tick"], 0) + size
            net[event["to_tick"]] = net.get(event["to_tick"], 0) - size
    return net.get(tick, 0)


def test_one_segment_is_tight_and_needs_no_list() -> None:
    market = small_market()
    result = answer("pool_segment_liquidity", inverse(market, 0, listed=False))
    low, high = ends(result["output"]["liquidity_after"])
    assert low <= 6 * 10**18 <= high
    assert (high - low) / high < Fraction(1, 10**9)


def test_a_tiny_trade_gives_a_wide_range_and_says_so() -> None:
    market = Market(10, 3000, 60)
    market.add(-6000, 6000, 10**6)
    market.open()
    market.trade(ANY_AMOUNT, down=True, exact_in=True, limit=market.pool.price - Q96 // 10**7)
    result = answer("pool_segment_liquidity", inverse(market, 0))
    low, high = ends(result["output"]["liquidity_after"])
    assert low <= 10**6 <= high
    assert high > 2 * low
    assert "loosely" in result["unresolved"][0]


def test_a_stop_on_a_tick_hides_the_liquidity_after_it() -> None:
    result = answer("pool_segment_liquidity", inverse(small_market(), 5))
    assert result["output"]["liquidity_after"] is None
    assert "exactly on a tick" in " ".join(result["unresolved"])


def test_hidden_liquidity_refusals() -> None:
    call = inverse(small_market(), 3)
    del call["crossed_ticks"]
    assert refused("pool_segment_liquidity", call).code == "UNIDENTIFIED"
    one = inverse(small_market(), 0)
    cases = [
        ({"price_after": one["price_before"]}, "UNIDENTIFIED", "$.price_after"),
        ({"direction": "token1_in"}, "INCONSISTENT", "$.price_after"),
        ({"amount_in": "2000000000000000"}, "INCONSISTENT", "$.amount_in"),
        ({"amount_out": "1"}, "INCONSISTENT", "$.amount_in"),
        ({"fee": 500}, "INCONSISTENT", "$.amount_in"),
        ({"crossed_ticks": [60]}, "INCONSISTENT", "$.crossed_ticks[0]"),
        ({"liquidity_before": "1"}, "INCONSISTENT", "$.amount_in"),
        ({"amount_in": "-1"}, "INVALID_INPUT", "$.amount_in"),
        ({"amount_in": None}, "INVALID_INPUT", "$.amount_in"),
    ]
    for wrong, code, field in cases:
        error = refused("pool_segment_liquidity", {**one, **wrong})
        assert (error.code, error.field) == (code, field), wrong


# Quote


def quote(market: Market, amount: int, **more: Any) -> Json:
    call = {**POOL, "fee": market.terms[0], "tick_spacing": market.terms[1], "state": market.state(100)}
    return {**call, "direction": "token0_in", "exact": "in", "amount": str(amount), **more}


@settings(deadline=None, max_examples=100)
@given(markets(), st.integers(1, 10**6), st.sampled_from(["token0_in", "token1_in"]))
def test_the_two_ways_to_quote_agree(market: Market, parts: int, direction: str) -> None:
    amount = max(1, market.pool.liquidity * parts // 10**7)
    call = quote(market, amount, direction=direction)
    try:
        one = answer("pool_quote", call)["output"]
    except LabError as error:  # More than the whole pool can take.
        assert error.code == "UNSUPPORTED"
        assert 0 <= int(error.details["most"]) < amount
        return
    assert int(one["amount_in"]) == amount
    assert 0 <= int(one["fee"]) <= amount
    if (got := int(one["amount_out"])) > 0:
        back = answer("pool_quote", quote(market, got, direction=direction, exact="out"))["output"]
        assert int(back["amount_out"]) == got
        again = answer("pool_quote", quote(market, int(back["amount_in"]), direction=direction))["output"]
        assert int(again["amount_out"]) >= got


LOCAL = {"block": 100, "price": str(Q96), "tick": 0, "ticks_from": -60, "ticks_to": 120}
MOST = 2**128 - 1


@pytest.mark.parametrize(
    ("tick", "gross", "net", "liquidity", "possible"),
    [
        (60, 200, -200, 100, False),  # The reviewer's case: the liquidity above the tick would be -100.
        (60, 200, -200, 200, True),
        (-60, 200, 200, 100, False),  # The same, downwards.
        (-60, 200, 200, 200, True),
        (60, 300, -100, 100, False),  # 200 end here, although the sum above the tick would be zero.
        (60, 300, -100, 200, True),
        (60, 2, 2, MOST - 1, False),  # More than 128 bits.
        (60, 2, 2, MOST - 2, True),
        (-60, 2, -2, MOST - 1, False),
        (-60, 2, -2, MOST - 2, True),
    ],
)
def test_the_active_liquidity_must_fit_the_listed_ticks(
    tick: int, gross: int, net: int, liquidity: int, possible: bool
) -> None:
    """A part of the ticks is enough to see it, and the trade need not get there."""
    rows = [{"tick": tick, "gross": str(gross), "net": str(net)}]
    state = {**LOCAL, "liquidity": str(liquidity), "ticks": rows}
    history = {"from_block": 101, "to_block": 101, "complete_because": "nothing happened"}
    scope = {**POOL, "fee": 3000, "tick_spacing": 60}
    replay = ("pool_replay", {**scope, "anchor": state, "history": history, "events": []}, "$.anchor")
    calls = [replay]
    for direction, exact in itertools.product(("token0_in", "token1_in"), ("in", "out")):
        trade = {"direction": direction, "exact": exact, "amount": "1"}
        calls.append(("pool_quote", {**scope, "state": state, **trade}, "$.state"))
    for name, call, place in calls:
        if possible:
            try:
                answer(name, call)
            except LabError as error:  # The trade may leave the known part.
                assert error.code == "UNIDENTIFIED"
        else:
            error = refused(name, call)
            assert (error.code, error.field) == ("INCONSISTENT", f"{place}.liquidity")
            assert (error.details["tick"], error.details["active_liquidity"]) == (tick, str(liquidity))


@settings(deadline=None, max_examples=100)
@given(markets(), st.integers(0, 40), st.integers(0, 40))
def test_a_true_part_of_the_ticks_is_never_called_impossible(market: Market, below: int, above: int) -> None:
    state, spacing = market.state(100), market.terms[1]
    near = market.pool.tick // spacing * spacing
    low, high = max(MIN_TICK, near - below * spacing), min(MAX_TICK, near + (above + 1) * spacing)
    ticks = [t for t in state["ticks"] if low <= int(t["tick"]) <= high]
    part = {**state, "ticks_from": low, "ticks_to": high, "ticks": ticks}
    try:
        answer("pool_quote", quote(market, 1, state=part))
    except LabError as error:  # The trade may leave the known part.
        assert error.code == "UNIDENTIFIED"
    # With nothing active, nothing can end above the price or start below it at the nearest listed tick.
    over = next((t for t in ticks if int(t["tick"]) > market.pool.tick), None)
    if over is not None and int(over["gross"]) != int(over["net"]):
        assert (
            refused("pool_quote", quote(market, 1, state={**part, "liquidity": "0"})).code == "INCONSISTENT"
        )


def test_quote_refusals() -> None:
    market = small_market()
    state = market.state(100)
    near = {**state, "ticks_from": 0, "ticks_to": 120, "ticks": []}
    assert refused("pool_quote", quote(market, 10**22, state=near)).code == "UNIDENTIFIED"
    away = {**state, "ticks_from": 120, "ticks_to": 180, "ticks": []}
    assert refused("pool_quote", quote(market, 1, state=away)).field == "$.state.ticks_from"
    assert refused("pool_quote", quote(market, 0)).code == "INVALID_INPUT"
    assert refused("pool_quote", quote(market, 10**40, exact="out")).code in {"UNIDENTIFIED", "UNSUPPORTED"}
