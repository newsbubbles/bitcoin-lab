"""Events and states of Morpho Blue markets, read from public Ethereum nodes.

The start state and the events come from one node. The end state comes from a second node of another operator.
"""

from __future__ import annotations

from typing import Any

from chain import ANCHOR, NODE, OTHER_NODE, argument, ask, calls, words
from fetch import save

MORPHO, IRM = "0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb", "0x870ac11d48b15db9a138cf899d20f13f79ba00bc"
MARKETS = (
    ("0x64d65c9a2d91c36d56fbc42d69e979335320169b3df63bf92789e2c8883fcc64", ANCHOR, 10_000),
    ("0x3a85e619751152991742810df6ec69ce473daef99e28a64ab2340d7b7ccfee49", ANCHOR, 20_000),
    ("0x4fa31e3f8ba345227d44e1cf48559eea53a90dd5311dc006984c060f2f311d96", ANCHOR, 20_000),
    ("0xe1b65304edd8ceaea9b629df4c3c926a37d1216e27900505c04f14b2ed279f33", 25_258_000, 4_000),
    ("0xae60b71b407e0517ead445b7113a7ffa07ea4a9379d526ade541a3e9ec777cb4", 26_061_000, 4_000),
)
"""Market id, start block and number of blocks.

In the 5,000 blocks before the start block, the first two were the busiest markets with bitcoin as
collateral, and the third one was the busiest market with a loan limit of 77%. The last two are here for their
bad debts, the two largest in dollars that we found in the 1.5 million blocks before the start block.
"""
EVENTS = {
    "0x9d9bd501d0657d7dfe415f779a620a62b78bc508ddc0891fbbd8b7ac0f8fce87": ("accrue", None, (0, 1, 2)),
    "0xedf8870433c83823eb071d3df1caa8d008f12f6440918c20d75a3602cda30fe0": ("supply", 3, (0, 1)),
    "0xa56fc0ad5702ec05ce63666221f796fb62437c32db1aa1aa075fc6484cf58fbf": ("withdraw", 2, (1, 2)),
    "0x570954540bed6b1304a87dfe815a5eda4a648f7097a16240dcd85c9b5fd42a43": ("borrow", 2, (1, 2)),
    "0x52acb05cebbd3cd39715469f22afbf5a17496295ef3bc9bb5944056c63ccaa09": ("repay", 3, (0, 1)),
    "0xa3b9472a1399e17e123f3c2e6586c23e504184d504de59cdaa2b375e880c6184": ("supply_collateral", 3, (0,)),
    "0xe80ebd7cc9223d7382aab2e0d1d6155c65651f83d53c8b9b06901d167e321142": ("withdraw_collateral", 2, (1,)),
    "0xa4946ede45d0c6f06a0f5ce92c9ad3b4751452d2fe0e25010783bcab57a67e41": ("liquidate", 3, (0, 1, 2, 3, 4)),
    "0x139d6f58e9a127229667c8e3b36e88890a66cfc8ab1024ddc513e189e125b75b": ("set_fee", None, (0,)),
}
"""Name, the topic with the owner of the position, and the places of the numbers in the data."""
TOTALS, PARAMETERS, POSITION = "0x5c60e39a", "0x2c3c9157", "0x93c52062"
RATE_AT_TARGET, SYMBOL, DECIMALS = "0x01977b57", "0x95d89b41", "0x313ce567"


def state(node: str, market: str, block: int) -> dict[str, int]:
    supply, supply_shares, borrow, borrow_shares, time, fee = calls(
        node, MORPHO, block, [TOTALS + market[2:]]
    )[0]
    ((rate,),) = calls(node, IRM, block, [RATE_AT_TARGET + market[2:]])
    return {
        "block": block,
        "time": time,
        "supply_assets": supply,
        "supply_shares": supply_shares,
        "borrow_assets": borrow,
        "borrow_shares": borrow_shares,
        "fee": fee,
        "rate_at_target": rate,
    }


def positions(node: str, market: str, block: int, accounts: list[str]) -> list[str]:
    asked = [POSITION + market[2:] + argument("", int(account, 16)) for account in accounts]
    return [" ".join(map(str, row)) for row in calls(node, MORPHO, block, asked)]


def token(address: int, block: int) -> dict[str, Any]:
    place = f"0x{address % 2**256:040x}"
    symbol, (decimals,) = calls(NODE, place, block, [SYMBOL, DECIMALS])
    raw = b"".join((word % 2**256).to_bytes(32, "big") for word in symbol[2:])
    return {"address": place, "symbol": raw.rstrip(b"\0").decode(), "decimals": decimals}


def event_rows(market: str, first: int, last: int) -> tuple[list[str], list[str]]:
    rows: list[str] = []
    accounts: list[str] = []
    for start in range(first, last + 1, 2_000):
        span = {"fromBlock": hex(start), "toBlock": hex(min(last, start + 1_999))}
        for log in ask(NODE, "eth_getLogs", {"address": MORPHO, "topics": [None, market], **span}):
            kind, owner, places = EVENTS[log["topics"][0]]
            data, who = words(log["data"][2:]), "-"
            if owner is not None:
                account = "0x" + log["topics"][owner][26:]
                if account not in accounts:
                    accounts.append(account)
                who = str(accounts.index(account))
            where = " ".join(str(int(log[k], 16)) for k in ("blockNumber", "logIndex", "blockTimestamp"))
            rows.append(f"{kind} {where} {who} " + " ".join(str(data[i]) for i in places))
    return rows, accounts


def main() -> None:
    markets = []
    for market, first, blocks in MARKETS:
        last = first + blocks
        loan, collateral, _, irm, limit = calls(NODE, MORPHO, first, [PARAMETERS + market[2:]])[0]
        if f"0x{irm:040x}" != IRM:
            raise ValueError(market)
        rows, accounts = event_rows(market, first + 1, last)
        ends = [ask(NODE, "eth_getBlockByNumber", hex(n), False) for n in (first, last)]
        markets.append(
            {
                "market": market,
                "loan": token(loan, first),
                "collateral": token(collateral, first),
                "loan_limit": limit,
                "anchor": state(NODE, market, first),
                "anchor_block_hash": ends[0]["hash"],
                "terminal": state(OTHER_NODE, market, last),
                "terminal_block_hash": ends[1]["hash"],
                "terminal_block_time": int(ends[1]["timestamp"], 16),
                "accounts": accounts,
                "anchor_positions": positions(NODE, market, first, accounts),
                "terminal_positions": positions(OTHER_NODE, market, last, accounts),
                "events": rows,
            }
        )
        print(markets[-1]["collateral"], markets[-1]["loan"], len(rows), "events", len(accounts), "accounts")
    save(
        "morpho_events.json",
        {
            "event_row": "kind block log time account numbers; the account is a place in accounts",
            "position_row": "supply_shares borrow_shares collateral, in the order of accounts",
            "contract": MORPHO,
            "irm": IRM,
            "start_and_events_from": NODE,
            "terminal_from": OTHER_NODE,
            "markets": markets,
        },
    )


if __name__ == "__main__":
    main()
