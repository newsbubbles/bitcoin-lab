"""The miner calculation on real blocks, against the operating hash rate that the miners report themselves."""

import statistics
from fractions import Fraction
from typing import Any

import pytest
from helpers import CLOCKS, answer, ends, number, records

from bitcoin_lab.capabilities.miners import subsidy_sats

BLOCKS = records("bitcoin_months.json")
ROWS = records("miner_months.json")["months"]


def network(month: str, kind: str = "difficulty_time") -> dict[str, Any]:
    known = BLOCKS["months"][month]
    year, number_of_month = map(int, month.split("-"))
    following = f"{year + number_of_month // 12}-{number_of_month % 12 + 1:02d}"
    size = {"difficulty_time": "seconds", "difficulty_work": "blocks"}[kind]
    whole, part = divmod(known["fees_sats"], 10**8)
    return {
        "start": f"{month}-01T00:00:00Z",
        "end": f"{following}-01T00:00:00Z",
        "first_height": known["first_height"],
        "last_height": known["last_height"],
        "fees_btc": f"{whole}.{part:08d}",
        "hash_rate": {
            "kind": kind,
            "segments": [{"difficulty": s["difficulty"], size: s[size]} for s in known["segments"]],
        },
    }


def implied(row: dict[str, Any], kind: str = "difficulty_time") -> dict[str, Any]:
    span = network(row["month"], kind)
    half = Fraction(1, 2) if "." not in row["mined_btc"] else Fraction(1, 200)
    mined = Fraction(row["mined_btc"])
    call = {
        "network": span,
        "miner": row["miner"],
        "start": span["start"],
        "end": span["end"],
        "mined_btc": {"low": str(float(mined - half)), "high": str(float(mined + half))},
        "output_scope": "own_machines",
        "payout": "unknown",
        "reported": {"ehs": row["average_operating_ehs"], "basis": "unknown"},
        **CLOCKS,
    }
    return dict(answer("miner_equivalent_hash", call)["output"])


def errors(rows: list[dict[str, Any]], kind: str = "difficulty_time") -> list[Fraction]:
    """Signed error in percent, at the middle of the rounded output."""
    return [100 * sum(ends(implied(r, kind)["equivalent_less_reported_share"])) / 2 for r in rows]


def size(values: list[Fraction]) -> float:
    return round(float(statistics.mean(abs(v) for v in values)), 2)


def test_one_month_block_by_block() -> None:
    """June 2025: what the miners claimed is the subsidy plus the fees, to the last satoshi."""
    exact = BLOCKS["exact"]
    subsidy = subsidy_sats(exact["first_height"], exact["last_height"])
    assert subsidy + exact["fees_sats"] == exact["claimed_reward_sats"]
    compact = BLOCKS["months"]["2025-06"]
    assert (compact["first_height"], compact["last_height"]) == (exact["first_height"], exact["last_height"])
    # The other months have fees from averages of the block service. The error for this month:
    off = Fraction(compact["fees_sats"] - exact["fees_sats"], exact["claimed_reward_sats"])
    assert 0 < off < Fraction(1, 10_000)


@pytest.mark.parametrize("kind", ["difficulty_time", "difficulty_work"])
def test_all_miner_months(kind: str) -> None:
    found = errors(ROWS, kind)
    assert len(found) == 48
    assert size(found) == {"difficulty_time": 0.47, "difficulty_work": 0.46}[kind]
    assert round(float(statistics.median(abs(v) for v in found)), 2) <= 0.15
    worst = max(zip(found, ROWS, strict=True), key=lambda pair: abs(pair[0]))
    assert (worst[1]["miner"], worst[1]["month"], round(float(worst[0]), 1)) == (
        "Riot Platforms",
        "2024-06",
        -10.9,
    )


def test_each_miner() -> None:
    by_miner: dict[str, list[dict[str, Any]]] = {}
    for row in ROWS:
        by_miner.setdefault(row["miner"], []).append(row)
    assert {m: (len(r), size(errors(r))) for m, r in by_miner.items()} == {
        "IREN": (16, 0.24),
        "Riot Platforms": (13, 1.19),
        "CleanSpark": (16, 0.12),
        "HIVE": (3, 0.43),
    }


def test_most_reports_agree_to_the_last_printed_digit() -> None:
    """This is a warning, not a success. Machines, rejected work and pool fees should differ by more.

    So the reported operating rate can itself come from paid work. No page says how it was measured.
    """
    inside = 0
    for row in ROWS:
        low, high = ends(implied(row)["equivalent_ehs"])
        reported = Fraction(row["average_operating_ehs"])
        half = Fraction(1, 2 * 10 ** len(row["average_operating_ehs"].partition(".")[2]))
        inside += low <= reported + half and high >= reported - half
    assert inside == 34


def test_better_than_deployed_capacity() -> None:
    """The simple rival: take the deployed hash rate at the end of the month as the average."""
    rows = [r for r in ROWS if "deployed_ehs_at_month_end" in r]
    rival = [
        100 * (Fraction(r["deployed_ehs_at_month_end"]) / Fraction(r["average_operating_ehs"]) - 1)
        for r in rows
    ]
    assert (len(rows), size(errors(rows)), size(rival)) == (13, 1.19, 25.83)


def test_the_way_back_gives_the_same_coins() -> None:
    row = next(r for r in ROWS if (r["miner"], r["month"]) == ("IREN", "2025-06"))
    span = network("2025-06")
    call = {
        "network": span,
        "miner": "IREN",
        "start": span["start"],
        "end": span["end"],
        "average_ehs": row["average_operating_ehs"],
        "hash_rate_basis": "operating_average",
        "pool_fee_share": "0",
        **CLOCKS,
    }
    expected = number(answer("miner_expected_btc", call)["output"]["expected_btc"])
    assert round(float(expected), 1) == 621.5  # the miner reported 620
    assert implied(row)["comparison_is_circular"] is None
