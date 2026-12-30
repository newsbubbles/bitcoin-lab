"""HTTP, MCP and the command line give the original's bytes. Only the time of receipt may differ."""

import json
import re
import subprocess
import sys
from http.client import HTTPConnection
from threading import Thread
from typing import Any

import pytest
from fixtures import load

from bitcoin_lab.adapters.http import make_server, respond
from bitcoin_lab.adapters.service import Service

HTTP_CASES = load("http.json.gz")


def timeless(text: str) -> str:
    return re.sub(r'"received_at":"[^"]+"', '"received_at":"T"', text)


@pytest.mark.parametrize("case", HTTP_CASES, ids=lambda c: f"{c['method']} {c['path']}")
def test_respond(case: dict[str, Any]) -> None:
    reply = respond(Service(), case["method"], case["path"], case["body"] or "")
    assert timeless(reply.text) == timeless(case["text"])
    assert reply.status == case["status"]
    for name, header in {
        "content_type": "content-type",
        "allow": "allow",
        "fingerprint": "x-lab-input-fingerprint",
    }.items():
        assert reply.headers.get(header) == case[name]


def test_same_answers_over_a_socket() -> None:
    server = make_server(Service(), port=0)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        connection = HTTPConnection(*server.server_address, timeout=30)
        for case in HTTP_CASES:
            if len(case["body"] or "") > 100_000:
                continue
            connection.request(case["method"], case["path"], case["body"])
            reply = connection.getresponse()
            assert (reply.status, timeless(reply.read().decode())) == (case["status"], timeless(case["text"]))
        connection.request("POST", "/api/v1/run", " " * 100_001)
        reply = connection.getresponse()
        assert (reply.status, json.loads(reply.read())["error"]["code"]) == (413, "REQUEST_TOO_LARGE")
    finally:
        server.shutdown()
        server.server_close()


def test_a_refusal_of_a_large_body_always_arrives() -> None:
    """Closing while the client still sends makes some systems throw the answer away."""
    server = make_server(Service(), port=0)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        for size in [100_001, 3_000_000] * 60:
            connection = HTTPConnection(*server.server_address, timeout=30)
            connection.request("POST", "/api/v1/run", b" " * size)
            assert connection.getresponse().status == 413
            connection.close()
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("case", load("cli.json.gz"), ids=lambda c: " ".join(c["argv"])[:40] or "none")
def test_command_line(case: dict[str, Any]) -> None:
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "bitcoin_lab", *case["argv"]],
        input=case["stdin"].encode(),
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert (done.returncode, done.stdout.decode(), done.stderr.decode()) == (
        case["code"],
        case["stdout"],
        case["stderr"],
    )
