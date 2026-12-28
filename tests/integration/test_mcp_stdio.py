"""A client that starts ``bitcoin-lab mcp`` and talks to it, as an agent would."""

import json
import subprocess
import sys
from typing import Any


def talk(*lines: str) -> tuple[list[Any], str]:
    done = subprocess.run(
        [sys.executable, "-m", "bitcoin_lab", "mcp"],
        input="\n".join(lines).encode(),
        capture_output=True,
        check=True,
        timeout=60,
    )
    return [json.loads(line) for line in done.stdout.decode().splitlines()], done.stderr.decode()


def call(number: int, method: str, **params: Any) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params})


def test_a_whole_session() -> None:
    seeds = {"scenario": {"preset": "capitulation"}, "seeds": [1, 2], "include_final": False}
    replies, log = talk(
        call(1, "initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "test"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        call(2, "tools/list"),
        "{not json",
        call(3, "tools/call", name="run_ensemble", arguments=seeds),
        call(4, "tools/call", name="run_ensemble", arguments={"seeds": ["one"]}),
        json.dumps({"jsonrpc": "2.0", "method": "ping"}),
        call(5, "no/such/method"),
    )
    assert [r["id"] for r in replies] == [1, 2, None, 3, 4, 5]
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    assert len(replies[1]["result"]["tools"]) == 18
    assert replies[2]["error"]["code"] == -32700
    good, bad = replies[3]["result"], replies[4]["result"]
    assert good["isError"] is False
    assert json.loads(good["content"][0]["text"]) == good["structuredContent"]
    assert bad["isError"] is True
    assert bad["structuredContent"]["error"]["field"] == "$.seeds[0]"
    assert replies[5]["error"]["code"] == -32601
    assert [json.loads(line)["status"] for line in log.splitlines()] == ["ok", "error"]
