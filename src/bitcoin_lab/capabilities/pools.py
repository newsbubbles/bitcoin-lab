"""One trading pool of the Uniswap v3 kind: its state after a history, its hidden liquidity, local quotes."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
from fractions import Fraction
from itertools import combinations, pairwise
from typing import Any

from bitcoin_lab.capabilities.fields import Choice, Field, Group, Kinds, ListOf, Text, Whole, refuse
from bitcoin_lab.capabilities.frame import Capability, Finding, capability
from bitcoin_lab.capabilities.numbers import Range
from bitcoin_lab.capabilities.pool_math import (
    ANY_AMOUNT,
    FEE_UNIT,
    MAX_LIQUIDITY,
    MAX_PRICE,
    MAX_TICK,
    MIN_PRICE,
    MIN_TICK,
    Q96,
    Pool,
    TickMap,
    Walk,
    price_at,
    tick_at,
    token0_between,
    token1_between,
    walk,
)

_SIGNED = 2**255 - 1
_PRICE = Whole("Square root price times 2**96, as the contract stores it.", MIN_PRICE, MAX_PRICE - 1)
_TICK = Whole("Tick.", MIN_TICK, MAX_TICK)
_LIQUIDITY = Whole("Active liquidity.", 0, MAX_LIQUIDITY)
_BLOCK = Whole("Block number.", 0, 2**63)
_POOL_FIELDS: Mapping[str, Field] = {
    "chain": Text("Chain of the pool, such as ethereum."),
    "pool": Text("Address of the pool contract. It must run the Uniswap v3 core code."),
    "fee": Whole("Swap fee in millionths: 500 is 0.05%.", 0, FEE_UNIT - 1),
    "tick_spacing": Whole("Tick spacing of the pool.", 1, 16383),
}
_STATE_FIELDS: Mapping[str, Field] = {
    "block": _BLOCK,
    "price": _PRICE,
    "tick": _TICK,
    "liquidity": _LIQUIDITY,
    "ticks_from": Whole(
        "Lowest tick of the part where every tick with liquidity is listed.", MIN_TICK, MAX_TICK
    ),
    "ticks_to": Whole("Highest tick of that part.", MIN_TICK, MAX_TICK),
    "ticks": ListOf(
        "Every tick with liquidity in that part.",
        Group(
            "One tick.",
            {
                "tick": _TICK,
                "gross": Whole("Liquidity of all positions that start or end here.", 1, MAX_LIQUIDITY),
                "net": Whole("Change of active liquidity when the price rises past it.", -_SIGNED, _SIGNED),
            },
        ),
        0,
        20_000,
    ),
}


def _scope(values: Mapping[str, Any]) -> dict[str, Any]:
    return {name: values[name] for name in _POOL_FIELDS}


def _tick_fits(price: int, tick: int) -> bool:
    """After a fall to exactly a tick, the contract stores the tick below."""
    found = tick_at(price)
    return tick == found or (tick == found - 1 and price == price_at(found))


def _state(state: Mapping[str, Any], spacing: int, path: str) -> tuple[Pool, TickMap]:
    """The pool at the anchor, once its own numbers agree with each other."""
    pool = Pool(state["price"], state["tick"], state["liquidity"])
    low, high = state["ticks_from"], state["ticks_to"]

    def wrong(place: str, message: str, hint: str) -> None:
        refuse("INCONSISTENT", f"{path}.{place}", message, hint)

    if low > high:
        wrong("ticks_to", "The known part of the ticks is empty", "Give the lowest tick first.")
    if not _tick_fits(pool.price, pool.tick):
        wrong("tick", "The tick does not belong to this price", "Read both from the same block.")
    seen: set[int] = set()
    for i, one in enumerate(state["ticks"]):
        tick = one["tick"]
        if tick in seen:
            refuse("DUPLICATE", f"{path}.ticks[{i}]", "This tick appears twice", "Give each tick once.")
        seen.add(tick)
        if tick % spacing or not low <= tick <= high:
            wrong(
                f"ticks[{i}].tick",
                "The tick is not possible here",
                "Use multiples of the tick spacing, inside the known part.",
            )
        if abs(one["net"]) > one["gross"] or (one["net"] - one["gross"]) % 2:
            wrong(f"ticks[{i}].net", "Net and gross cannot both be right", "Read both from the same block.")
    if low == MIN_TICK:
        below = sum(t["net"] for t in state["ticks"] if t["tick"] <= pool.tick)
        if below != pool.liquidity:
            wrong(
                "liquidity",
                "The ticks below the price do not add up to the active liquidity",
                "A tick is missing, or the ticks and the liquidity are from different blocks.",
            )
    above = sum(t["net"] for t in state["ticks"] if t["tick"] > pool.tick)
    if high == MAX_TICK and pool.tick >= low - 1 and pool.liquidity + above != 0:
        wrong(
            "liquidity",
            "The ticks above the price do not end the active liquidity",
            "A tick is missing, or the ticks and the liquidity are from different blocks.",
        )
    ticks = TickMap.of(low, high, state["ticks"])
    _possible(pool, ticks, f"{path}.liquidity")
    return pool, ticks


def _possible(pool: Pool, ticks: TickMap, path: str) -> None:
    """Refuse a state that would reach negative or too much liquidity at a listed tick."""
    tick = ticks.misfit(pool.tick, pool.liquidity)
    if tick is not None:
        refuse(
            "INCONSISTENT",
            path,
            "The active liquidity does not fit the positions at a listed tick",
            "Read the active liquidity and all ticks of the known part at the same block. In a history, an "
            "event before this place can be missing.",
            {"tick": tick, "active_liquidity": str(pool.liquidity)},
        )


# Replay

_LOG = Whole("Position of the event in its block: the log index.", 0, 2**63)
_AMOUNTS: Mapping[str, Field] = {
    "amount0": Whole("Raw units of token0.", 0, _SIGNED),
    "amount1": Whole("Raw units of token1.", 0, _SIGNED),
}
_POSITION = Group(
    "Liquidity that is added or removed.",
    {
        "block": _BLOCK,
        "log": _LOG,
        "from_tick": _TICK,
        "to_tick": _TICK,
        "liquidity": _LIQUIDITY,
        **_AMOUNTS,
    },
)
_REPLAY_FIELDS: Mapping[str, Field] = {
    **_POOL_FIELDS,
    "anchor": Group("State of the pool at the end of one block.", _STATE_FIELDS),
    "history": Group(
        "The blocks that the list of events covers.",
        {
            "from_block": _BLOCK,
            "to_block": _BLOCK,
            "complete_because": Text("How you know that no event of these blocks is missing."),
        },
    ),
    "events": ListOf(
        "Every swap, mint and burn of the pool in these blocks, in chain order.",
        Kinds(
            "What happened.",
            {
                "swap": Group(
                    "A trade, with the state that the pool reports after it.",
                    {
                        "block": _BLOCK,
                        "log": _LOG,
                        "amount0": Whole("Token0 that the pool got, or gave if negative.", -_SIGNED, _SIGNED),
                        "amount1": Whole("Token1 that the pool got, or gave if negative.", -_SIGNED, _SIGNED),
                        "price": _PRICE,
                        "tick": _TICK,
                        "liquidity": _LIQUIDITY,
                    },
                ),
                "mint": _POSITION,
                "burn": _POSITION,
            },
        ),
        0,
        200_000,
    ),
    "terminal": Group(
        "State that somebody else read at the end of the last block, to compare with.",
        {"block": _BLOCK, "price": _PRICE, "tick": _TICK, "liquidity": _LIQUIDITY},
    ),
}


def _position(pool: Pool, ticks: TickMap, event: Mapping[str, Any], spacing: int, path: str) -> Pool:
    low, high, adds = event["from_tick"], event["to_tick"], event["kind"] == "mint"
    if low >= high or low % spacing or high % spacing:
        refuse(
            "INCONSISTENT",
            f"{path}.from_tick",
            "No position can have these ticks",
            "Use two different multiples of the tick spacing, the lower one first.",
        )
    one, two, size = price_at(low), price_at(high), event["liquidity"]
    active = low <= pool.tick < high
    now = pool.price if active else one if pool.tick < low else two
    due0 = token0_between(now, two, size, round_up=adds)
    due1 = token1_between(one, now, size, round_up=adds)
    if (due0, due1) != (event["amount0"], event["amount1"]):
        refuse(
            "INCONSISTENT",
            path,
            f"The amounts of this {event['kind']} do not fit the price of the pool",
            "An event before it is missing, repeated or out of order.",
            {"calculated": [str(due0), str(due1)]},
        )
    change = size if adds else -size
    known = ticks.change(low, change, change) and ticks.change(high, change, -change)
    after = pool.liquidity + (change if active else 0)
    if not known or not 0 <= after <= MAX_LIQUIDITY:
        refuse(
            "INCONSISTENT",
            f"{path}.liquidity",
            "More liquidity is added than a pool can hold" if adds else "More is removed than there was",
            "An earlier event is missing, or the anchor is wrong.",
        )
    moved = Pool(pool.price, pool.tick, after)
    _possible(moved, ticks, f"{path}.liquidity")
    return moved


def _attempts(
    pool: Pool, ticks: TickMap, terms: tuple[int, int], *, down: bool, trade: tuple[int, int, int]
) -> Iterator[tuple[str, Walk]]:
    """The three ways to order a swap. The event does not say which one it was."""
    paid, received, price = trade
    far = MIN_PRICE + 1 if down else MAX_PRICE - 1
    yield "exact_in", walk(pool, ticks, terms, paid, exact_in=True, limit=far)
    with suppress(OverflowError):
        yield "exact_out", walk(pool, ticks, terms, received, exact_in=False, limit=far)
    yield "price_limit", walk(pool, ticks, terms, ANY_AMOUNT, exact_in=True, limit=price)


def _swap(
    pool: Pool, ticks: TickMap, terms: tuple[int, int], event: Mapping[str, Any], path: str
) -> tuple[Pool, str, int]:
    after = Pool(event["price"], event["tick"], event["liquidity"])
    down = after.price < pool.price or (after.price == pool.price and event["amount0"] > 0)
    paid, received = (event["amount0"], -event["amount1"]) if down else (event["amount1"], -event["amount0"])
    if paid < 0 or received < 0 or not _tick_fits(after.price, after.tick):
        refuse(
            "INCONSISTENT",
            path,
            "The amounts, the price and the tick of this swap do not fit together",
            "Check the signs: what the pool got is positive. If they are right, an event is missing.",
        )
    low, high = price_at(ticks.low), price_at(ticks.high)
    if not (low <= pool.price <= high and low <= after.price <= high):
        _possible(after, ticks, f"{path}.liquidity")
        return after, "event_only", 0
    for way, found in _attempts(pool, ticks, terms, down=down, trade=(paid, received, after.price)):
        if found.inside and (found.after, found.paid, found.received) == (after, paid, received):
            return after, way, len(found.crossed)
    return refuse(
        "INCONSISTENT",
        path,
        "This swap does not follow from the state before it",
        "An event before it is missing, repeated or out of order, or a tick is missing from the anchor. "
        "A pool with other code than the Uniswap v3 core is not supported.",
        {
            "block": event["block"],
            "log": event["log"],
            "state_before": [str(pool.price), str(pool.tick), str(pool.liquidity)],
        },
    )


def _in_history(values: Mapping[str, Any]) -> None:
    anchor, history = values["anchor"], values["history"]
    if history["from_block"] != anchor["block"] + 1 or history["to_block"] < anchor["block"]:
        refuse(
            "CLOCK_MISMATCH",
            "$.history.from_block",
            "The history does not continue from the anchor",
            "Start at the block after the anchor. For no blocks, end at the anchor block.",
        )
    last = (anchor["block"], -1)
    for i, event in enumerate(values["events"]):
        place = (event["block"], event["log"])
        if place == last:
            refuse("DUPLICATE", f"$.events[{i}]", "This event appears twice", "Give each event once.")
        if place < last or not history["from_block"] <= place[0] <= history["to_block"]:
            refuse(
                "CLOCK_MISMATCH",
                f"$.events[{i}]",
                "The event is out of order or outside the history",
                "Sort by block, then by log index.",
            )
        last = place
    terminal = values["terminal"]
    if terminal is not None and terminal["block"] != history["to_block"]:
        refuse(
            "CLOCK_MISMATCH",
            "$.terminal.block",
            "The state to compare with is from another block",
            "Read it at the end of the last block of the history.",
        )


def _price_ratio(price: int) -> Fraction:
    return Fraction(price * price, Q96 * Q96)


def _replay(values: dict[str, Any]) -> Finding:
    spacing = values["tick_spacing"]
    pool, ticks = _state(values["anchor"], spacing, "$.anchor")
    _in_history(values)
    ways = {"exact_in": 0, "exact_out": 0, "price_limit": 0, "event_only": 0}
    crossings = positions = 0
    for i, event in enumerate(values["events"]):
        path = f"$.events[{i}]"
        if event["kind"] == "swap":
            pool, way, crossed = _swap(pool, ticks, (values["fee"], spacing), event, path)
            ways[way] += 1
            crossings += crossed
        else:
            pool = _position(pool, ticks, event, spacing, path)
            positions += 1
    terminal, history, anchor = values["terminal"], values["history"], values["anchor"]
    residual = None
    if terminal is not None:
        residual = {
            "price": terminal["price"] - pool.price,
            "tick": terminal["tick"] - pool.tick,
            "liquidity": terminal["liquidity"] - pool.liquidity,
        }
    unresolved = [
        "A missing mint or burn away from the price shows only when the price gets there.",
        "Fees earned by positions are not calculated.",
    ]
    if ways["event_only"]:
        unresolved.insert(
            0,
            f"{ways['event_only']} swaps left the known part of the ticks. "
            "Their result was taken from the event and not recalculated.",
        )
    if residual is not None and any(residual.values()):
        unresolved.insert(0, "The state that was read differs from the replay. One of the two is wrong.")
    return Finding(
        output={
            "price": pool.price,
            "tick": pool.tick,
            "liquidity": pool.liquidity,
            "token1_per_token0": _price_ratio(pool.price),
            "ticks_from": ticks.low,
            "ticks_to": ticks.high,
            "ticks": [{"tick": t, "gross": ticks.gross[t], "net": ticks.net[t]} for t in ticks.ticks],
        },
        scope={**_scope(values), "at_end_of_block": history["to_block"]},
        assumptions=[
            f"No event is missing, because: {history['complete_because']}",
            "The pool runs the Uniswap v3 core code.",
        ],
        unresolved=unresolved,
        coverage={
            "anchor_block": anchor["block"],
            "blocks_since_anchor": history["to_block"] - anchor["block"],
            "positions_recalculated": positions,
            "swaps_recalculated": sum(ways.values()) - ways["event_only"],
            "swaps_by_way": ways,
            "ticks_crossed": crossings,
        },
        residual=residual,
    )


# Hidden liquidity

_DIRECTION = Choice("The token that goes into the pool.", ("token0_in", "token1_in"))
_INVERSE_FIELDS: Mapping[str, Field] = {
    **_POOL_FIELDS,
    "direction": _DIRECTION,
    "amount_in": Whole("What the pool got, with the fee, in raw units.", 0, _SIGNED),
    "amount_out": Whole("What the pool gave, in raw units.", 0, _SIGNED),
    "price_before": _PRICE,
    "price_after": _PRICE,
    "crossed_ticks": ListOf(
        "Ticks with liquidity that the price passed, in the order of the trade. Leave it out if you do not "
        "know them. The answer then exists only if the move stayed between two neighbouring ticks.",
        _TICK,
        0,
        60,
    ),
    "liquidity_before": Whole(
        "Active liquidity just before the swap, if known. Not usable if the swap starts exactly on a tick.",
        0,
        MAX_LIQUIDITY,
    ),
}
Rows = tuple[Sequence[Fraction], Fraction, Fraction]


def _spaced(price: int, spacing: int) -> int:
    """The first tick of the pool with a price above this one."""
    return (tick_at(price) // spacing + 1) * spacing


def _on_tick(price: int, spacing: int) -> bool:
    """Whether liquidity can change exactly at this price."""
    tick = tick_at(price)
    return tick % spacing == 0 and price_at(tick) == price


def _corners(one: Rows, two: Rows) -> Iterator[dict[int, Fraction]]:
    """Every corner of: no value below zero, and both weighted sums between their ends."""
    size = range(len(one[0]))
    if all(row[1] <= 0 <= row[2] for row in (one, two)):
        yield {}
    for i in size:
        for row, other in ((one, two), (two, one)):
            for end in row[1:]:
                value = end / row[0][i]
                if value >= 0 and other[1] <= value * other[0][i] <= other[2]:
                    yield {i: value}
    for i, j in combinations(size, 2):
        divisor = one[0][i] * two[0][j] - one[0][j] * two[0][i]
        if divisor == 0:
            continue
        for a in one[1:]:
            for b in two[1:]:
                first = (a * two[0][j] - b * one[0][j]) / divisor
                second = (b * one[0][i] - a * two[0][i]) / divisor
                if first >= 0 and second >= 0:
                    yield {i: first, j: second}


def _path(values: Mapping[str, Any], *, down: bool) -> list[int]:
    """The prices where one segment ends and the next one starts."""
    before, after, spacing = values["price_before"], values["price_after"], values["tick_spacing"]
    low, high = min(before, after), max(before, after)
    crossed = values["crossed_ticks"]
    if crossed is None:
        following = _spaced(low, spacing)
        if following <= MAX_TICK and price_at(following) < high:
            refuse(
                "UNIDENTIFIED",
                "$.crossed_ticks",
                "The price passed a place where the liquidity can change",
                "List the ticks with liquidity that it passed, or an empty list if there were none.",
            )
        return [before, after]
    for i, tick in enumerate(crossed):
        if tick % spacing or not low < price_at(tick) < high:
            refuse(
                "INCONSISTENT",
                f"$.crossed_ticks[{i}]",
                "The trade did not pass this tick",
                "Use multiples of the tick spacing, strictly between the two prices.",
            )
    if any((a <= b) if down else (a >= b) for a, b in pairwise(crossed)):
        refuse(
            "INCONSISTENT",
            "$.crossed_ticks",
            "The ticks are not in the order of the trade",
            "Falling for token0 in, rising for token1 in, and each tick once.",
        )
    return [before, *(price_at(t) for t in crossed), after]


def _stops(prices: Sequence[int], spacing: int, *, down: bool) -> int:
    """How many times the contract can have rounded: once at each stop, and once at the end."""
    group = 256 * spacing
    first = 0 if down else group - spacing
    low, high = min(prices), max(prices)
    tick = (tick_at(low) - first) // group * group + first
    edges = set()
    while tick <= MAX_TICK:
        if tick >= MIN_TICK:
            price = price_at(tick)
            if price > high:
                break
            if price >= low and price != prices[0]:
                edges.add(price)
        tick += group
    return len(edges | set(prices[1:-1])) + 1


def _bounds(values: Mapping[str, Any], prices: Sequence[int], *, down: bool) -> tuple[Rows, Rows]:
    """What came in and what went out, each as a sum over the segments with its rounding."""
    spacing, after = values["tick_spacing"], prices[-1]
    token0 = [abs(Q96 * (Fraction(1, a) - Fraction(1, b))) for a, b in pairwise(prices)]
    token1 = [Fraction(abs(a - b), Q96) for a, b in pairwise(prices)]
    unit0, unit1 = Fraction(Q96, after * (after - 1)), Fraction(1, Q96)
    coming, going = (token0, token1) if down else (token1, token0)
    unit_in, unit_out = (unit0, unit1) if down else (unit1, unit0)
    stops = _stops(prices, spacing, down=down)
    share = Fraction(FEE_UNIT - values["fee"], FEE_UNIT)
    most_in = values["amount_in"] * share
    last = min(Fraction(MAX_LIQUIDITY), most_in / coming[-1])
    slack = last
    if _on_tick(after, spacing):
        slack += MAX_LIQUIDITY
    least_in = (values["amount_in"] - stops) * share - stops - 1 - slack * unit_in
    most_out = values["amount_out"] + stops + last * unit_out
    return (coming, least_in, most_in), (going, Fraction(values["amount_out"]), most_out)


def _segments(values: dict[str, Any]) -> Finding:
    before, after = values["price_before"], values["price_after"]
    down = values["direction"] == "token0_in"
    if before == after:
        refuse(
            "UNIDENTIFIED",
            "$.price_after",
            "The price did not move, so any large enough liquidity fits",
            "Use a swap that moved the price.",
        )
    if (after < before) != down:
        refuse(
            "INCONSISTENT",
            "$.price_after",
            "The price moved the wrong way for this direction",
            "Token0 in makes the price fall. Token1 in makes it rise.",
        )
    prices = _path(values, down=down)
    rows = _bounds(values, prices, down=down)
    given = values["liquidity_before"]
    if given is not None and _on_tick(before, values["tick_spacing"]):
        refuse(
            "UNIDENTIFIED",
            "$.liquidity_before",
            "The trade starts exactly on a tick, so it may have traded against other liquidity",
            "Leave it out.",
        )
    if given is not None:
        rows = tuple((w[1:], a - given * w[0], b - given * w[0]) for w, a, b in rows)  # type: ignore[assignment]
    corners = list(_corners(*rows))
    free = range(len(rows[0][0]))
    found: list[tuple[int, int]] = [] if given is None else [(given, given)]
    for i in free:
        ends = [c.get(i, Fraction(0)) for c in corners] or [Fraction(0)]
        low, high = min(ends), min(max(ends), Fraction(MAX_LIQUIDITY))
        found.append((-(-low.numerator // low.denominator), high.numerator // high.denominator))
    if not corners or any(low > high for low, high in found):
        refuse(
            "INCONSISTENT",
            "$.amount_in",
            "No liquidity fits both amounts",
            "Check the fee, the raw units, the two prices and the ticks that were passed.",
        )
    unresolved = []
    if any(high > low * 2 for low, high in found):
        unresolved.append(
            "At least one segment is held only loosely: its high end is more than twice its low."
        )
    on_tick = _on_tick(after, values["tick_spacing"])
    if on_tick:
        unresolved.append("The price ended exactly on a tick, so the active liquidity after it is not known.")
    segments = [
        {
            "price_from": one,
            "price_to": two,
            "liquidity": Range(Fraction(low), Fraction(high)),
            "relative_width": Fraction(high - low, high) if high else Fraction(0),
        }
        for (one, two), (low, high) in zip(pairwise(prices), found, strict=True)
    ]
    return Finding(
        output={
            "segments": segments,
            "liquidity_after": None if on_tick else segments[-1]["liquidity"],
        },
        scope={**_scope(values), "direction": values["direction"]},
        assumptions=[
            "The two amounts and the two prices belong to one swap, with no other event between.",
            "The list of passed ticks is complete."
            if values["crossed_ticks"] is not None
            else "No tick of the pool lies between the two prices, so the liquidity did not change.",
            "Each range holds every liquidity that fits. With several segments, not every combination fits.",
        ],
        unresolved=unresolved,
        coverage={"segments": len(segments), "given": int(given is not None)},
    )


# Quote

_QUOTE_FIELDS: Mapping[str, Field] = {
    **_POOL_FIELDS,
    "state": Group("State of the pool at the end of one block.", _STATE_FIELDS),
    "direction": _DIRECTION,
    "exact": Choice("Which side of the trade the amount fixes.", ("in", "out")),
    "amount": Whole("Raw units of the fixed side.", 1, _SIGNED),
}


def _quote(values: dict[str, Any]) -> Finding:
    pool, ticks = _state(values["state"], values["tick_spacing"], "$.state")
    down, exact_in = values["direction"] == "token0_in", values["exact"] == "in"
    if not price_at(ticks.low) <= pool.price <= price_at(ticks.high):
        refuse(
            "UNIDENTIFIED",
            "$.state.ticks_from",
            "The price is outside the known part of the ticks",
            "List the ticks around the price.",
        )
    limit = MIN_PRICE + 1 if down else MAX_PRICE - 1
    try:
        found = walk(
            pool,
            ticks,
            (values["fee"], values["tick_spacing"]),
            values["amount"],
            exact_in=exact_in,
            limit=limit,
        )
    except OverflowError as error:
        refuse("UNSUPPORTED", "$.amount", str(error), "Ask for a smaller amount.")
    if found.inside and (found.paid if exact_in else found.received) != values["amount"]:
        refuse(
            "UNSUPPORTED",
            "$.amount",
            "The whole pool cannot fill this amount",
            "Ask for a smaller amount.",
            {"most": str(found.paid if exact_in else found.received)},
        )
    if not found.inside:
        refuse(
            "UNIDENTIFIED",
            "$.amount",
            "The trade goes beyond the known part of the ticks",
            "Ask for a smaller amount, or list more ticks.",
        )
    ratio = _price_ratio(found.after.price) / _price_ratio(pool.price)
    return Finding(
        output={
            "amount_in": found.paid,
            "amount_out": found.received,
            "fee": found.fee,
            "price_after": found.after.price,
            "tick_after": found.after.tick,
            "liquidity_after": found.after.liquidity,
            "price_change": ratio - 1,
            "crossed_ticks": list(found.crossed),
        },
        scope={
            **_scope(values),
            "at_end_of_block": values["state"]["block"],
            "direction": values["direction"],
        },
        assumptions=[
            "The trade is the first event after this block.",
            "The pool runs the Uniswap v3 core code.",
        ],
        unresolved=["Gas, other pools, and trades that come first."],
        coverage={"ticks_from": ticks.low, "ticks_to": ticks.high, "ticks_crossed": len(found.crossed)},
    )


CAPABILITIES: tuple[Capability, ...] = (
    capability(
        "pool_replay",
        version=2,
        validation="exact_protocol",
        about="Price, tick, active liquidity and ticks of one pool after a complete list of events. "
        "Every event is recalculated and must fit exactly.",
        never="Not a state if an event is missing, and not the depth of the whole market.",
        fields=_REPLAY_FIELDS,
        optional=("terminal",),
        work=_replay,
    ),
    capability(
        "pool_segment_liquidity",
        validation="conditional_bounds",
        about="The liquidity that one swap traded against, from its two amounts and two prices, as a range "
        "that allows for every rounding of the contract.",
        never="Not the liquidity at prices that the swap did not reach.",
        fields=_INVERSE_FIELDS,
        optional=("crossed_ticks", "liquidity_before"),
        work=_segments,
    ),
    capability(
        "pool_quote",
        version=2,
        validation="exact_protocol",
        about="What one swap would pay and get in one pool, if it came first after a known block.",
        never="Not a price impact for the whole market, and not a promise that the trade can be made.",
        fields=_QUOTE_FIELDS,
        work=_quote,
    ),
)
