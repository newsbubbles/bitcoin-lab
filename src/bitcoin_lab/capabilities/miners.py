"""What the network paid per unit of hash rate, and what a miner's own output says about its machines."""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from typing import Any

from bitcoin_lab.capabilities.fields import (
    Choice,
    Field,
    Group,
    Kinds,
    ListOf,
    Moment,
    Quantity,
    Text,
    Whole,
    refuse,
)
from bitcoin_lab.capabilities.frame import Capability, Finding, capability
from bitcoin_lab.capabilities.numbers import Range, exactly

HALVING_BLOCKS = 210_000
SATS = 10**8
EXA = 10**18
HASHES_PER_DIFFICULTY = Fraction(2**48, 65535)
"""Expected hashes for one block at difficulty 1: 2^256 over the largest target, 65535 * 2^208."""

_DIFFICULTY = Quantity("Difficulty from the block headers.", above_zero=True)
_NETWORK = Group(
    "The whole network in the period. A block belongs to the period by one declared clock.",
    {
        "start": Moment("Start of the period."),
        "end": Moment("End of the period, not included."),
        "first_height": Whole("Height of the first block.", 0, 10**7),
        "last_height": Whole("Height of the last block.", 0, 10**7),
        "fees_btc": Quantity("All transaction fees of these blocks, in BTC.", ranged=True),
        "hash_rate": Kinds(
            "How the network's average hash rate is known.",
            {
                "reported_average": Group(
                    "An average over this same period that somebody published.",
                    {"ehs": Quantity("Average in EH/s.", above_zero=True, ranged=True), "by": Text("Who.")},
                ),
                "difficulty_work": Group(
                    "The expected work of the blocks that were found, over the seconds of the period.",
                    {
                        "segments": ListOf(
                            "Blocks at each difficulty, in order.",
                            Group(
                                "One difficulty.",
                                {"difficulty": _DIFFICULTY, "blocks": Whole("Blocks found.", 1, 10**7)},
                            ),
                            1,
                        )
                    },
                ),
                "difficulty_time": Group(
                    "The seconds at each difficulty. This gives what a steady machine can expect. The luck "
                    "of the whole network drops out.",
                    {
                        "segments": ListOf(
                            "Time at each difficulty, in order.",
                            Group(
                                "One difficulty.",
                                {"difficulty": _DIFFICULTY, "seconds": Whole("Seconds.", 1, 10**10)},
                            ),
                            1,
                        )
                    },
                ),
            },
        ),
    },
)
_MINER: Mapping[str, Field] = {
    "miner": Text("Name of the miner."),
    "start": Moment("Start of the miner's report period."),
    "end": Moment("End of the miner's report period, not included."),
}


def subsidy_sats(first: int, last: int) -> int:
    """New coins of the blocks from ``first`` to ``last``, both included."""
    result, height = 0, first
    while height <= last:
        era = height // HALVING_BLOCKS
        stop = min(last, (era + 1) * HALVING_BLOCKS - 1)
        result += (stop - height + 1) * ((50 * SATS) >> era if era < 64 else 0)
        height = stop + 1
    return result


def _hash_rate(rate: Mapping[str, Any], blocks: int, seconds: int, path: str) -> Range:
    if rate["kind"] == "reported_average":
        ehs: Range = rate["ehs"]
        return ehs
    if rate["kind"] == "difficulty_work":
        found = sum(s["blocks"] for s in rate["segments"])
        if found != blocks:
            refuse(
                "INCONSISTENT",
                f"{path}.segments",
                f"The segments hold {found} blocks, but the heights span {blocks}",
                "Give every block of the period exactly once.",
            )
        work = Fraction(sum(s["difficulty"].low * s["blocks"] for s in rate["segments"]))
        work *= HASHES_PER_DIFFICULTY
        return exactly(work / seconds / EXA)
    spent = sum(s["seconds"] for s in rate["segments"])
    if spent != seconds:
        refuse(
            "INCONSISTENT",
            f"{path}.segments",
            f"The segments last {spent} seconds, but the period lasts {seconds}",
            "Give every second of the period exactly once.",
        )
    # Blocks that one hash per second can expect in the period. The network rate is then blocks over this.
    share = Fraction(
        sum(s["seconds"] / (s["difficulty"].low * HASHES_PER_DIFFICULTY) for s in rate["segments"])
    )
    return exactly(blocks / share / EXA)


def _network(values: Mapping[str, Any]) -> tuple[dict[str, Any], Range]:
    """The parts of the network's reward, and BTC per average EH/s over the period."""
    path, network = "$.network", values["network"]
    seconds = int((network["end"] - network["start"]).total_seconds())
    if seconds <= 0:
        refuse(
            "CLOCK_MISMATCH", f"{path}.end", "The period ends before it starts", "Give the period in order."
        )
    if values["observed_at"] < network["end"]:
        refuse(
            "CLOCK_MISMATCH",
            "$.observed_at",
            "The period had not ended yet",
            "Observe the blocks and the output at or after the end of the period.",
        )
    first, last = network["first_height"], network["last_height"]
    if last < first:
        refuse(
            "INCONSISTENT",
            f"{path}.last_height",
            "The last block is before the first",
            "Give heights in order.",
        )
    ehs = _hash_rate(network["hash_rate"], last - first + 1, seconds, f"{path}.hash_rate")
    subsidy = exactly(Fraction(subsidy_sats(first, last), SATS))
    reward = subsidy + network["fees_btc"]
    per_ehs = reward.over(ehs)
    parts = {
        "blocks": last - first + 1,
        "seconds": seconds,
        "subsidy_btc": subsidy,
        "fees_btc": network["fees_btc"],
        "reward_btc": reward,
        "network_ehs": ehs,
        "btc_per_average_ehs": per_ehs,
        "btc_per_average_ehs_day": per_ehs.times(exactly(Fraction(86400, seconds))),
    }
    return parts, per_ehs


def _scope(values: Mapping[str, Any], **more: Any) -> dict[str, Any]:
    network = values["network"]
    return {
        "start": network["start"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": network["end"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "network_hash_rate_method": network["hash_rate"]["kind"],
        **more,
    }


_REWARD_ASSUMPTIONS = [
    "The fees are all fees of exactly these blocks.",
    "Subsidy follows the halving schedule. A miner who claimed less than allowed is not corrected.",
]
_LUCK = {
    "reported_average": "How the publisher measured the network's hash rate.",
    "difficulty_work": "Luck: the number of blocks found moves the network's rate by about 1 part in the "
    "square root of the number of blocks.",
    "difficulty_time": "network_ehs here is the rate at which these blocks are the expected number. "
    "It is not a measurement of the network.",
}


def _reward(values: dict[str, Any]) -> Finding:
    parts, _ = _network(values)
    return Finding(
        output=parts,
        scope=_scope(values),
        assumptions=_REWARD_ASSUMPTIONS,
        unresolved=[_LUCK[values["network"]["hash_rate"]["kind"]]],
        coverage={"blocks": parts["blocks"]},
    )


def _same_period(values: Mapping[str, Any]) -> None:
    for name in ("start", "end"):
        if values[name] != values["network"][name]:
            refuse(
                "CLOCK_MISMATCH",
                f"$.{name}",
                "The miner's period is not the network's period",
                "Give both for the same period. Do not stretch one to fit the other.",
            )


_PAYOUT = {
    "pay_per_share": "The pool pays for work done, at its own fee and its own estimate of fees per block.",
    "blocks_found": "The miner or its pool earns only when it finds blocks, so luck is in the output.",
    "unknown": "The payout rule is not known. Luck, pool fees and payout delay can all be in the output.",
}
_PAYOUT_FIELD = Choice("How the miner is paid: for its work, for blocks found, or not known.", tuple(_PAYOUT))


def _equivalent(values: dict[str, Any]) -> Finding:
    if values["output_scope"] != "own_machines":
        refuse(
            "UNSUPPORTED",
            "$.output_scope",
            f"Output of kind {values['output_scope']} does not measure the miner's own machines",
            "Give only the coins that the miner's own machines earned. Take out hosted customers, "
            "partners' shares and purchases first.",
        )
    _same_period(values)
    parts, per_ehs = _network(values)
    if per_ehs.low == 0:
        refuse(
            "UNIDENTIFIED",
            "$.network.fees_btc",
            "These blocks can have paid nothing, so output does not lead back to a hash rate",
            "Give blocks with a subsidy, or fees that are surely above zero.",
        )
    equivalent = values["mined_btc"].over(per_ehs)
    label, circular = values["reported"], None
    residual = relative = None
    unresolved = [_PAYOUT[values["payout"]], _LUCK[values["network"]["hash_rate"]["kind"]]]
    if label is not None:
        residual = equivalent - label["ehs"]
        relative = residual.over(label["ehs"])
        circular = {"machines": False, "production": True, "unknown": None}[label["basis"]]
        if circular:
            unresolved.append(
                "The reported rate was itself derived from production. Agreement proves nothing."
            )
        elif circular is None:
            unresolved.append("It is not known if the reported rate was derived from production.")
    return Finding(
        output={
            "equivalent_ehs": equivalent,
            "btc_per_average_ehs": per_ehs,
            "network": parts,
            "reported_ehs": None if label is None else label["ehs"],
            "equivalent_less_reported_ehs": residual,
            "equivalent_less_reported_share": relative,
            "comparison_is_circular": circular,
        },
        scope=_scope(values, miner=values["miner"], output_scope="own_machines", payout=values["payout"]),
        assumptions=[
            *_REWARD_ASSUMPTIONS,
            "The miner earned the same reward per hash as the network's average.",
            "The coins were earned in this period, not only paid in it.",
        ],
        unresolved=unresolved,
        coverage={"blocks": parts["blocks"]},
        residual=residual,
    )


def _expected(values: dict[str, Any]) -> Finding:
    _same_period(values)
    parts, per_ehs = _network(values)
    kept = exactly(1) - values["pool_fee_share"]
    expected = values["average_ehs"].times(per_ehs).times(kept)
    return Finding(
        output={"expected_btc": expected, "btc_per_average_ehs": per_ehs, "network": parts},
        scope=_scope(values, miner=values["miner"], hash_rate_basis=values["hash_rate_basis"]),
        assumptions=[
            *_REWARD_ASSUMPTIONS,
            "The machines hashed at this average over the whole period.",
        ],
        unresolved=[
            _LUCK[values["network"]["hash_rate"]["kind"]],
            "The real output also has luck, payout delay and downtime that the average does not show.",
            *(
                ["Installed capacity is not running capacity. This is a ceiling, not an expectation."]
                if values["hash_rate_basis"] == "installed"
                else []
            ),
        ],
        coverage={"blocks": parts["blocks"]},
    )


_NETWORK_FIELD: Mapping[str, Field] = {"network": _NETWORK}

CAPABILITIES: tuple[Capability, ...] = (
    capability(
        "network_reward_rate",
        validation="exact_accounting",
        about="Subsidy plus fees of a span of blocks, and BTC earned per average EH/s.",
        never="It is not a price, a profit, or a forecast of later periods.",
        fields=_NETWORK_FIELD,
        work=_reward,
        version=2,
    ),
    capability(
        "miner_equivalent_hash",
        validation="empirical_estimator",
        about="The average hash rate that would have earned a miner's own output at the network's reward.",
        never="It is a reward equivalent. It is not a measurement of machines, not installed capacity, and "
        "not proof that a miner's report is right or wrong.",
        version=2,
        fields={
            **_NETWORK_FIELD,
            **_MINER,
            "mined_btc": Quantity(
                "BTC mined in the period. Give the range of a rounded number: 620 is 619.5 to 620.5.",
                ranged=True,
            ),
            "output_scope": Choice(
                "Whose machines earned the coins.",
                ("own_machines", "hosted", "pool_payouts", "total", "unknown"),
            ),
            "payout": _PAYOUT_FIELD,
            "reported": Group(
                "The average operating hash rate that the miner reports for this period, to compare with.",
                {
                    "ehs": Quantity("Average in EH/s.", above_zero=True, ranged=True),
                    "basis": Choice(
                        "What the reported rate was measured from.", ("machines", "production", "unknown")
                    ),
                },
            ),
        },
        optional=("reported",),
        work=_equivalent,
    ),
    capability(
        "miner_expected_btc",
        validation="empirical_estimator",
        about="The BTC that an average hash rate would have earned at the network's reward.",
        never="It is not the miner's real output, and not a forecast of later periods.",
        fields={
            **_NETWORK_FIELD,
            **_MINER,
            "average_ehs": Quantity("Average over the period in EH/s.", ranged=True),
            "hash_rate_basis": Choice(
                "What the average describes.", ("operating_average", "installed", "assumed")
            ),
            "pool_fee_share": Quantity(
                "Part of the reward that the pool keeps: 0.01 is 1%. Give 0 for none.", 0, 1, ranged=True
            ),
        },
        work=_expected,
        version=2,
    ),
)
