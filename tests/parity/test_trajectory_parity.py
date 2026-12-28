"""Every frozen trajectory of the original, day by day, character for character."""

import hashlib
import json
from typing import Any

import pytest
from fixtures import load

from bitcoin_lab.compat.text import dumps
from bitcoin_lab.engine.scenario import simulate
from bitcoin_lab.engine.step import StepReceipt, Trajectory


def original_row(trajectory: Trajectory, day: int) -> dict[str, Any]:
    """The original's row for one day, with its names and order."""
    snapshot = trajectory.steps[day - 1].snapshot if day else trajectory.start
    receipt: StepReceipt | None = trajectory.steps[day - 1].receipt if day else None
    s = snapshot.state
    flows = [{"label": f.label, "value": f.usd_m} for f in receipt.flows] if receipt else []
    if receipt:
        flows.append({"label": "Inventory constraint adjustment", "value": receipt.clipped_usd_m})
    return {
        "day": s.day,
        "price": s.price_usd,
        "realcap": s.realized_cap_usd,
        "supply": s.supply_btc,
        "holders": s.holdings_btc._asdict(),
        "bases": s.cost_basis_usd._asdict(),
        "ex": s.exchange_btc,
        "depth": s.depth_usd_m,
        "oi": s.open_interest_usd_m,
        "vuln": s.vulnerable_long_share,
        "ret": s.last_return,
        "liqs": receipt.forced_exit_usd_m if receipt else 0,
        "flows": flows,
        "net": receipt.net_spot_usd_m if receipt else 0,
        "otcBTC": receipt.otc_btc if receipt else 0,
        "rotation": receipt.rotated_btc if receipt else 0,
        "deposit": receipt.deposit_btc if receipt else 0,
        "capDelta": receipt.realized_cap_change_usd if receipt else 0,
        "check": s.ledger_error_btc if receipt else 0,
    }


@pytest.mark.parametrize("case", load("trajectories_presets.json.gz"), ids=lambda c: c["id"])
def test_full_rows(case: dict[str, Any]) -> None:
    trajectory = simulate(case["params"], case["days"])
    assert len(case["rows"]) == case["days"] + 1
    for day, want in enumerate(case["rows"]):
        assert json.loads(dumps(original_row(trajectory, day))) == want, f"day {day}"


SHARDS = 12


@pytest.mark.parametrize("shard", range(SHARDS))
def test_hashed_rows(shard: int) -> None:
    cases = load("trajectories_wide.json.gz")[shard::SHARDS]
    wrong = []
    for case in cases:
        trajectory = simulate(case["params"], case["days"])
        for day, want in enumerate(case["row_sha256"]):
            row = dumps(original_row(trajectory, day))
            if hashlib.sha256(row.encode()).hexdigest()[:16] != want:
                wrong.append((case["id"], day))
                break
    assert not wrong, f"{len(wrong)} of {len(cases)} cases differ, first {wrong[:10]}"
