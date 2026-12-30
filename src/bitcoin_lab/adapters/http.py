"""The original's HTTP contract. ``respond`` is a plain function; ``serve`` puts it on a local port."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socket import SHUT_WR
from time import monotonic
from typing import Any, Final
from urllib.parse import urlsplit

from bitcoin_lab.adapters import mcp
from bitcoin_lab.adapters.service import (
    MAX_REQUEST_CHARACTERS,
    CapabilityService,
    Service,
    Tools,
    read_json,
)
from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.errors import error_dict

HOST: Final = "127.0.0.1"
DEFAULT_PORT: Final = 8787
CAPABILITIES: Final = "/api/v1/capabilities"
"""GET lists them, POST to a name runs one, and ``/mcp`` below it is their own MCP endpoint."""
READ_ROUTES: Mapping[str, str] = {
    "/api/v1/describe": "describe_model",
    "/api/v1/invariants": "check_invariants",
    "/api/v1/relationships": "list_relationships",
}
WRITE_ROUTES: Mapping[str, str] = {
    "/api/v1/run": "run_scenario",
    "/api/v1/ensemble": "run_ensemble",
    "/api/v1/compare": "compare_scenarios",
    "/api/v1/sweep": "sweep_parameter",
    "/api/v1/benchmark": "benchmark_hypothesis",
    "/api/v1/signal-benchmark": "benchmark_signal",
    "/api/v1/relationships/evaluate": "evaluate_relationship",
    "/api/v1/relationships/solve": "solve_relationship",
    "/api/v1/relationships/compose": "compose_relationships",
    "/api/v1/relationships/fit": "fit_relationship",
    "/api/v1/relationships/benchmark": "benchmark_relationship",
    "/api/v1/declare-forecast": "declare_forecast",
    "/api/v1/score-forecast": "score_forecast",
    "/api/v1/paper/open": "open_paper_account",
    "/api/v1/paper/advance": "advance_paper_account",
}


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    text: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)


def _json(value: object, status: int = 200, headers: Mapping[str, str] | None = None) -> Response:
    base = {"content-type": "application/json; charset=utf-8", "cache-control": "no-store"}
    return Response(status, dumps(value), {**base, **(headers or {})})


def _mcp(service: Tools, method: str, body: str) -> Response:
    if method != "POST":
        headers = {"content-type": "text/plain;charset=UTF-8", "allow": "POST"}
        return Response(405, "MCP endpoint expects JSON-RPC POST", headers)
    reply = mcp.answer(service, service.read(body))
    return Response(202) if reply is None else _json(reply)


def _capability(tools: CapabilityService, method: str, name: str, body: str) -> Response:
    if name == "mcp":
        return _mcp(tools, method, body)
    if method != ("POST" if name else "GET"):
        return _json({"error": "Method not allowed"}, 405)
    if not name:
        return _json(tools.catalog())
    result, receipt = tools.invoke(name, tools.read(body))
    return _json(result, headers={"x-lab-received-at": receipt["received_at"]})


def respond(service: Service, method: str, target: str, body: str = "") -> Response:
    """Answer one request. No socket is needed, so tests and other servers can call it directly."""
    path = urlsplit(target).path
    try:
        if path == "/mcp":
            return _mcp(service, method, body)
        if path == CAPABILITIES or path.startswith(CAPABILITIES + "/"):
            tools = CapabilityService(service.clock, service.log)
            return _capability(tools, method, path[len(CAPABILITIES) + 1 :], body)
        name = READ_ROUTES.get(path) or WRITE_ROUTES.get(path)
        if name is None:
            return _json({"error": "Not found"}, 404)
        if method != ("GET" if path in READ_ROUTES else "POST"):
            return _json({"error": "Method not allowed"}, 405)
        arguments = {} if path in READ_ROUTES else read_json(body)
        result, receipt = service.invoke(name, arguments)
        stamps = {
            "x-lab-received-at": receipt["received_at"],
            "x-lab-input-fingerprint": receipt["input_fingerprint"],
        }
        return _json(result, headers=stamps)
    except Exception as error:
        return _json({"error": error_dict(error)}, 400)


_DISCARD_SECONDS = 5
_TOO_LARGE = Response(413, dumps({"error": {"code": "REQUEST_TOO_LARGE", "hint": "Split large requests."}}))
_NO_LENGTH = Response(
    411, dumps({"error": {"code": "REQUEST_ERROR", "hint": "Send the body with a Content-Length header."}})
)


def make_server(service: Service, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """A server on this machine only. Port 0 picks a free port."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "bitcoin-lab"
        sys_version = ""
        timeout = 30

        def _receive(self) -> str | Response:
            """The body as text, or a refusal without reading it."""
            length = self.headers.get("content-length", "0")
            if self.headers.get("transfer-encoding") or not (length.isascii() and length.isdigit()):
                return _NO_LENGTH
            if len(length) > 9 or int(length) > MAX_REQUEST_CHARACTERS:
                return _TOO_LARGE
            return self.rfile.read(int(length)).decode("utf-8-sig", "replace")

        def _handle(self) -> None:
            body = self._receive()
            if isinstance(body, Response):
                self.close_connection = True
                reply = body
            else:
                reply = respond(service, self.command, self.path, body)
            content = reply.text.encode("utf-8")
            self.send_response(reply.status)
            for name, value in reply.headers.items():
                self.send_header(name, value)
            self.send_header("content-length", str(len(content)))
            if self.close_connection:
                self.send_header("connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(content)
            if isinstance(body, Response):
                self._discard()

        def _discard(self) -> None:
            """Take what the client still sends. Without this, some systems throw the answer away."""
            end = monotonic() + _DISCARD_SECONDS
            with suppress(OSError):
                self.wfile.flush()
                self.connection.shutdown(SHUT_WR)
                self.connection.settimeout(1)
                while monotonic() < end and self.rfile.read1(65_536):
                    pass

        def log_message(self, format: str, *args: Any) -> None:
            """Silent: the service writes one line for each operation."""

    for method in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        setattr(Handler, f"do_{method}", Handler._handle)
    return ThreadingHTTPServer((HOST, port), Handler)
