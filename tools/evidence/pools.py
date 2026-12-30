"""Events and states of Uniswap v3 pools, read from public Ethereum nodes.

The start state and the events come from one node. The end state comes from a second node of another operator.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from fetch import get, save

NODE, OTHER_NODE = "https://rpc.mevblocker.io", "https://eth.drpc.org"
ANCHOR = 26_700_000
"""One block for every pool, chosen before any event was read."""
POOLS = {
    "USDC/WETH 0.05%": ("0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640", 1_500, 4_000),
    "WBTC/WETH 0.3%": ("0xcbcdf9626bc03e24f779434178a73a0b4bad62ed", 20_000, None),
    "USDC/USDT 0.01%": ("0x3416cf6c708da44db2624d63ea0aaef7113527c6", 3_000, 300),
}
"""Address, number of blocks, and how many ticks to read on each side of the price. None reads every tick."""
SWAP = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
MINT = "0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde"
BURN = "0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c"
OTHER = {
    "0x70935338e69775456a85ddef226c395fb668b63fa0115f5f20610b388e6ca9c0": "collect",
    "0xbdbdb71d7860376ba52b25a5028beea23581364a40522f6bcfb86bb1f2dca633": "flash",
    "0x596b573906218d3411850b26a6b437d6c4522fdb43d2d2386263f86d50b8b151": "collect protocol fee",
}
"""Events that change neither the price nor the liquidity."""
SLOT0, LIQUIDITY, FEE, SPACING = "0x3850c7bd", "0x1a686502", "0xddca3f43", "0xd0c93a7c"
BITMAP, TICKS = "0x5339c296", "0xf30dba93"
MULTICALL, AGGREGATE = "0xca11bde05977b3631167028862be2a173976ca11", "0x252dba42"
MAX_TICK = 887272


def ask(node: str, method: str, *params: Any) -> Any:
    return json.loads(get(node, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))["result"]


def signed(word: str) -> int:
    value = int(word, 16)
    return value - 2**256 if value >> 255 else value


def words(data: str) -> list[int]:
    return [signed(data[i : i + 64]) for i in range(0, len(data), 64)]


def calls(node: str, pool: str, block: int, asked: Sequence[str]) -> list[list[int]]:
    """Many reads of one contract at one block, packed into a few calls of the Multicall contract."""
    results = []
    for start in range(0, len(asked), 200):
        part = [d.removeprefix("0x") for d in asked[start : start + 200]]
        items = [
            pool.removeprefix("0x").zfill(64)
            + f"{64:064x}{len(d) // 2:064x}"
            + d.ljust(-(-len(d) // 64) * 64, "0")
            for d in part
        ]
        offsets, place = "", 32 * len(items)
        for item in items:
            offsets, place = offsets + f"{place:064x}", place + len(item) // 2
        data = f"{AGGREGATE}{32:064x}{len(items):064x}{offsets}{''.join(items)}"
        body = ask(node, "eth_call", {"to": MULTICALL, "data": data}, hex(block))[2 + 3 * 64 :]
        for i in range(len(items)):
            at = int(body[64 * i : 64 * (i + 1)], 16) * 2
            size = int(body[at : at + 64], 16) * 2
            results.append(words(body[at + 64 : at + 64 + size]))
    return results


def argument(selector: str, value: int) -> str:
    return selector + format(value % 2**256, "064x")


def state(node: str, pool: str, block: int) -> dict[str, int]:
    slot, liquidity = calls(node, pool, block, [SLOT0, LIQUIDITY])
    return {"block": block, "price": slot[0], "tick": slot[1], "liquidity": liquidity[0]}


def tick_rows(pool: str, block: int, spacing: int, low: int, high: int) -> list[str]:
    group = 256 * spacing
    places = list(range(low // group, high // group + 1))
    maps = calls(NODE, pool, block, [argument(BITMAP, p) for p in places])
    ticks = [
        (place * 256 + bit) * spacing
        for place, (bits,) in zip(places, maps, strict=True)
        for bit in range(256)
        if bits % 2**256 >> bit & 1
    ]
    ticks = [t for t in ticks if low <= t <= high]
    found = calls(NODE, pool, block, [argument(TICKS, t) for t in ticks])
    return [f"{t} {f[0]} {f[1]}" for t, f in zip(ticks, found, strict=True)]


def event_rows(pool: str, first: int, last: int) -> tuple[list[str], dict[str, int]]:
    rows, left_out = [], dict.fromkeys(OTHER.values(), 0)
    for start in range(first, last + 1, 2_000):
        span = {"address": pool, "fromBlock": hex(start), "toBlock": hex(min(last, start + 1_999))}
        for log in ask(NODE, "eth_getLogs", span):
            topic, data = log["topics"][0], words(log["data"][2:])
            where = f"{int(log['blockNumber'], 16)} {int(log['logIndex'], 16)}"
            if topic == SWAP:
                rows.append(f"swap {where} {data[0]} {data[1]} {data[2]} {data[4]} {data[3]}")
            elif topic in {MINT, BURN}:
                kind = "mint" if topic == MINT else "burn"
                size, amount0, amount1 = data[-3:]
                low, high = signed(log["topics"][2][2:]), signed(log["topics"][3][2:])
                rows.append(f"{kind} {where} {low} {high} {size} {amount0} {amount1}")
            else:
                left_out[OTHER[topic]] += 1
    return rows, left_out


def main() -> None:
    pools = []
    for name, (address, blocks, around) in POOLS.items():
        (fee,), (spacing,) = calls(NODE, address, ANCHOR, [FEE, SPACING])
        start = state(NODE, address, ANCHOR)
        low = -MAX_TICK if around is None else start["tick"] - around
        high = MAX_TICK if around is None else start["tick"] + around
        rows, left_out = event_rows(address, ANCHOR + 1, ANCHOR + blocks)
        first, last = (ask(NODE, "eth_getBlockByNumber", hex(ANCHOR + n), False) for n in (0, blocks))
        pools.append(
            {
                "name": name,
                "pool": address,
                "fee": fee,
                "tick_spacing": spacing,
                "anchor": start | {"ticks_from": low, "ticks_to": high},
                "anchor_block_hash": first["hash"],
                "ticks": tick_rows(address, ANCHOR, spacing, low, high),
                "terminal": state(OTHER_NODE, address, ANCHOR + blocks),
                "terminal_block_hash": last["hash"],
                "terminal_block_time": int(last["timestamp"], 16),
                "events": rows,
                "events_left_out": left_out,
            }
        )
        print(name, fee, spacing, len(pools[-1]["ticks"]), "ticks", len(rows), "events", left_out)
    save(
        "pool_events.json",
        {
            "tick_row": "tick gross net",
            "swap_row": "swap block log amount0 amount1 price tick liquidity",
            "position_row": "mint or burn, block log from_tick to_tick liquidity amount0 amount1",
            "start_and_events_from": NODE,
            "terminal_from": OTHER_NODE,
            "pools": pools,
        },
    )


if __name__ == "__main__":
    main()
