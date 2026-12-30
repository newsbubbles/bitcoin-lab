from fractions import Fraction
from typing import Any

from helpers import CLOCKS, answer, change, ends, number, refused
from hypothesis import given
from hypothesis import strategies as st

from bitcoin_lab.capabilities.miners import subsidy_sats

PERIOD = {"start": "2025-06-01T00:00:00Z", "end": "2025-07-01T00:00:00Z"}
NETWORK: dict[str, Any] = {
    **PERIOD,
    "first_height": 900_000,
    "last_height": 903_999,
    "fees_btc": "100",
    "hash_rate": {"kind": "reported_average", "ehs": "900", "by": "a made-up site"},
}
MINER: dict[str, Any] = {
    "network": NETWORK,
    "miner": "Example Miner",
    **PERIOD,
    "mined_btc": "126",
    "output_scope": "own_machines",
    "payout": "pay_per_share",
    **CLOCKS,
}
EXPECT: dict[str, Any] = {
    "network": NETWORK,
    "miner": "Example Miner",
    **PERIOD,
    "average_ehs": "9",
    "hash_rate_basis": "operating_average",
    "pool_fee_share": "0",
    **CLOCKS,
}
EQUIVALENT, EXPECTED = "miner_equivalent_hash", "miner_expected_btc"


def test_subsidy_follows_the_halvings() -> None:
    assert subsidy_sats(0, 0) == 50 * 10**8
    assert subsidy_sats(839_999, 840_000) == 625_000_000 + 312_500_000
    assert subsidy_sats(0, 210_000 * 64 + 5) == 2_099_999_997_690_000


def test_reward_rate() -> None:
    output = answer("network_reward_rate", {"network": NETWORK, **CLOCKS})["output"]
    assert (output["subsidy_btc"], output["reward_btc"]) == ("12500", "12600")
    assert (output["btc_per_average_ehs"], output["blocks"]) == ("14", "4000")


def test_the_two_directions_agree() -> None:
    assert answer(EQUIVALENT, MINER)["output"]["equivalent_ehs"] == "9"
    assert answer(EXPECTED, EXPECT)["output"]["expected_btc"] == "126"
    rounded = answer(EQUIVALENT, {**MINER, "mined_btc": {"low": "125.5", "high": "126.5"}})
    low, high = ends(rounded["output"]["equivalent_ehs"])
    assert low < 9 < high


def test_a_constant_difficulty_gives_the_same_rate_by_work_and_by_time() -> None:
    def rate(kind: str, **size: int) -> Fraction:
        method = {"kind": kind, "segments": [{"difficulty": "126000000000000", **size}]}
        call = {"network": {**NETWORK, "hash_rate": method}, **CLOCKS}
        return number(answer("network_reward_rate", call)["output"]["network_ehs"])

    work = rate("difficulty_work", blocks=4000)
    assert work == rate("difficulty_time", seconds=30 * 86400)
    exact = Fraction(126 * 10**12 * 4000 * 2**48, 65535 * 30 * 86400 * 10**18)
    assert abs(work - exact) < Fraction(1, 10**17)


def test_only_the_own_machines_count() -> None:
    for scope in ("hosted", "pool_payouts", "total", "unknown"):
        error = refused(EQUIVALENT, {**MINER, "output_scope": scope})
        assert (error.code, error.field) == ("UNSUPPORTED", "$.output_scope")


def test_refusals() -> None:
    late = "2025-07-02T00:00:00Z"
    assert refused(EQUIVALENT, {**MINER, "end": late}).code == "CLOCK_MISMATCH"
    assert refused(EXPECTED, {**EXPECT, "end": late}).code == "CLOCK_MISMATCH"
    assert refused(EQUIVALENT, change(MINER, "network.end", PERIOD["start"])).code == "CLOCK_MISMATCH"
    assert refused(EQUIVALENT, change(MINER, "network.last_height", 5)).code == "INCONSISTENT"
    for bad in ("0", None, "-1"):
        assert refused(EQUIVALENT, change(MINER, "network.hash_rate.ehs", bad)).code == "INVALID_INPUT"
    part = [{"difficulty": "1000", "blocks": 3999}]
    work = change(MINER, "network.hash_rate", {"kind": "difficulty_work", "segments": part})
    assert refused(EQUIVALENT, work).code == "INCONSISTENT"
    part = [{"difficulty": "1000", "seconds": 5}]
    time = change(MINER, "network.hash_rate", {"kind": "difficulty_time", "segments": part})
    assert refused(EQUIVALENT, time).field == "$.network.hash_rate.segments"


def test_the_period_must_have_ended() -> None:
    early = {"observed_at": "2025-01-01T00:00:00Z", "available_at": "2025-01-01T00:00:00Z"}
    for name, call in (
        ("network_reward_rate", {"network": NETWORK, **CLOCKS}),
        (EQUIVALENT, MINER),
        (EXPECTED, EXPECT),
    ):
        error = refused(name, {**call, **early})
        assert (error.code, error.field) == ("CLOCK_MISMATCH", "$.observed_at")
        assert answer(name, {**call, "observed_at": PERIOD["end"]})


def test_blocks_that_paid_nothing_give_no_hash_rate() -> None:
    """All coins are mined by then, so the subsidy is zero."""
    late = {**NETWORK, "first_height": 7000000, "last_height": 7000000, "fees_btc": "0"}
    for fees in ("0", {"low": "0", "high": "1"}):
        error = refused(EQUIVALENT, {**MINER, "network": {**late, "fees_btc": fees}, "mined_btc": "0"})
        assert (error.code, error.field) == ("UNIDENTIFIED", "$.network.fees_btc")
    assert answer(EXPECTED, {**EXPECT, "network": late})["output"]["expected_btc"] == "0"


def test_a_label_made_from_production_is_flagged() -> None:
    label = {"ehs": "9.5", "basis": "production"}
    result = answer(EQUIVALENT, {**MINER, "reported": label})
    assert result["output"]["comparison_is_circular"] is True
    assert result["residual"] == "-0.5"
    assert any("Agreement proves nothing" in u for u in result["unresolved"])
    result = answer(EQUIVALENT, {**MINER, "reported": {**label, "basis": "machines"}})
    assert result["output"]["comparison_is_circular"] is False
    assert answer(EQUIVALENT, MINER)["output"]["comparison_is_circular"] is None


def test_installed_capacity_is_called_a_ceiling() -> None:
    result = answer(EXPECTED, {**EXPECT, "hash_rate_basis": "installed"})
    assert any("ceiling" in u for u in result["unresolved"])


@given(st.integers(1, 10**6), st.integers(1, 10**6), st.integers(0, 10**5), st.integers(0, 99))
def test_the_output_gives_back_the_hash_rate(own: int, network: int, fees: int, fee_percent: int) -> None:
    """Calculate the output of a known hash rate, then find that rate again."""
    changed = {**NETWORK, "fees_btc": fees, "hash_rate": {**NETWORK["hash_rate"], "ehs": network}}
    call = {**EXPECT, "network": changed, "average_ehs": own, "pool_fee_share": "0"}
    mined = number(answer(EXPECTED, call)["output"]["expected_btc"])
    back = {**MINER, "network": changed, "mined_btc": answer(EXPECTED, call)["output"]["expected_btc"]}
    found = number(answer(EQUIVALENT, back)["output"]["equivalent_ehs"])
    assert abs(found - own) <= Fraction(network + 1, 10**17)
    fee = answer(EXPECTED, {**call, "pool_fee_share": f"0.{fee_percent:02d}"})
    assert abs(number(fee["output"]["expected_btc"]) - mined * (100 - fee_percent) / 100) < Fraction(
        1, 10**17
    )
