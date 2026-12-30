"""The capabilities over the command line, HTTP and MCP, and the parts of a receipt."""

import json
import subprocess
import sys
from decimal import Decimal
from typing import Any

import pytest
from helpers import CLOCKS, answer
from test_funds import CALL, NAME

from bitcoin_lab.adapters.http import respond
from bitcoin_lab.adapters.service import Service
from bitcoin_lab.capabilities import CAPABILITIES, list_capabilities
from bitcoin_lab.capabilities.frame import CLASSES, digest
from bitcoin_lab.operations import list_operations

TEXT = json.dumps(CALL)
ROOT = "/api/v1/capabilities"


def command(*arguments: str, text: str = "") -> tuple[int, Any]:
    call = [sys.executable, "-m", "bitcoin_lab", "capabilities", *arguments]
    done = subprocess.run(call, input=text.encode(), capture_output=True, timeout=60, check=False)  # noqa: S603
    return done.returncode, json.loads(done.stdout or done.stderr)


def test_the_two_lists_stay_apart() -> None:
    names = {c["name"] for c in list_capabilities()}
    assert names == set(CAPABILITIES)
    assert len(list_operations()) == 18
    assert not names & {o["name"] for o in list_operations()}


@pytest.mark.parametrize("name", CAPABILITIES)
def test_each_capability_says_what_it_rests_on(name: str) -> None:
    entry = next(c for c in list_capabilities() if c["name"] == name)
    assert entry["validation"] in CLASSES
    assert entry["evidence"]["status"] in ("checked", "provisional")
    assert bool(entry["evidence"]["checks"]) == (entry["evidence"]["status"] == "checked")
    assert set(CLOCKS) <= set(entry["inputSchema"]["required"])
    json.dumps(entry)


def test_the_same_answer_everywhere() -> None:
    direct = answer(NAME, CALL)
    assert command(NAME, TEXT) == (0, direct)
    assert command(NAME, "-", text=TEXT) == (0, direct)
    reply = respond(Service(), "POST", f"{ROOT}/{NAME}", TEXT)
    assert (reply.status, json.loads(reply.text)) == (200, direct)
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": NAME, "arguments": CALL}}
    reply = respond(Service(), "POST", f"{ROOT}/mcp", json.dumps(request))
    assert json.loads(reply.text)["result"]["structuredContent"] == direct


def test_a_refusal_everywhere() -> None:
    code, error = command(NAME, "{}")
    assert (code, error["error"]["code"]) == (2, "INVALID_INPUT")
    reply = respond(Service(), "POST", f"{ROOT}/{NAME}", "{}")
    assert (reply.status, json.loads(reply.text)["error"]["field"]) == (400, error["error"]["field"])
    assert json.loads(respond(Service(), "GET", ROOT, "").text)
    code, error = command("no_such_thing", "{}")
    assert (code, error["error"]["code"]) == (2, "UNKNOWN_CAPABILITY")


def test_json_numbers_lose_no_digit() -> None:
    raw = TEXT.replace('"total": "100"', '"total": 9007199254740993.000000000000000001')
    code, result = command(NAME, raw)
    assert code == 0
    assert result["output"]["products"][0]["cash_creations"] == "9007199254740903.000000000000000001"


def test_a_receipt_is_deterministic_and_covers_everything() -> None:
    first, second = answer(NAME, CALL), answer(NAME, dict(reversed(CALL.items())))
    assert first == second
    body = {k: v for k, v in first.items() if k != "receipt_id"}
    assert first["receipt_id"] == digest(body)
    assert first["input_sha256"] == digest(CALL)
    assert first["output_sha256"] == digest(first["output"])
    assert digest({"a": 5}) == digest({"a": "5"}) == digest({"a": Decimal(5)})
    assert answer(NAME, {**CALL, "source": "another source"})["receipt_id"] != first["receipt_id"]
