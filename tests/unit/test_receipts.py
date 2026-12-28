import itertools
import json

from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.parameters import DEFAULTS
from bitcoin_lab.domain.state import DayInputs
from bitcoin_lab.engine.scenario import initialize, schedule
from bitcoin_lab.engine.step import run, step
from bitcoin_lab.operations import execute_operation
from bitcoin_lab.receipts import digest, operation_receipt, step_receipt


def test_digest_reads_content_not_spelling() -> None:
    assert digest({"a": 1, "b": [2.0]}) == digest({"b": [2], "a": 1.0})
    assert digest("😀") != digest("😁"), "the legacy fingerprint cannot tell these apart"
    assert digest({"a": 1}) != digest({"a": 2})


def test_operation_receipt_repeats() -> None:
    arguments = {"scenario": {"overrides": {"days": 3}}}
    a, b = (
        operation_receipt("run_scenario", arguments, execute_operation("run_scenario", arguments))
        for _ in range(2)
    )
    assert a == b
    assert a["receipt_id"] == digest({k: v for k, v in a.items() if k != "receipt_id"})


def test_step_receipts_form_a_chain() -> None:
    path = run(initialize(DEFAULTS), schedule(DEFAULTS, 5))
    before, receipts = path.start, []
    for result in path.steps:
        receipts.append(step_receipt(before, result))
        before = result.snapshot
    for earlier, later in itertools.pairwise(receipts):
        assert earlier["after_sha256"] == later["before_sha256"]
    assert json.loads(dumps(receipts[0]))["day"] == 1
    assert "limitations" in receipts[0]


def test_a_changed_input_changes_the_receipt() -> None:
    start = initialize(DEFAULTS)
    a = step_receipt(start, step(start, DayInputs(1)))
    b = step_receipt(start, step(start, DayInputs(1, etf_usd_m=1)))
    assert a["before_sha256"] == b["before_sha256"]
    assert a["input_sha256"] != b["input_sha256"]
    assert a["after_sha256"] != b["after_sha256"]
