"""Model Context Protocol: JSON-RPC messages, over HTTP or over standard input and output."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any, BinaryIO

from bitcoin_lab.adapters.service import Tools
from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.errors import LabError, error_dict
from bitcoin_lab.domain.parameters import MODEL_VERSION

PROTOCOL_VERSION = "2026-07-28"
SERVER = {"name": "bitcoin-systems-lab", "version": MODEL_VERSION}
CAPABILITIES: Mapping[str, Any] = {"tools": {}}


def _member(value: object, name: str) -> Any:
    return value.get(name) if isinstance(value, Mapping) else None


def _call_tool(service: Tools, params: object) -> dict[str, Any]:
    try:
        arguments = _member(params, "arguments")
        result, receipt = service.invoke(_member(params, "name"), {} if arguments is None else arguments)
    except Exception as error:
        failure = {"error": error_dict(error)}
        return {
            "isError": True,
            "content": [{"type": "text", "text": dumps(failure)}],
            "structuredContent": failure,
        }
    return {
        "_meta": {"receipt": receipt},
        "content": [{"type": "text", "text": dumps(result)}],
        "structuredContent": result,
        "isError": False,
    }


def answer(service: Tools, message: object) -> dict[str, Any] | None:
    """Answer one JSON-RPC message. None means that there is nothing to send back."""
    if message is None:
        raise LabError(
            "OPERATION_ERROR", None, "The message is null", "Send one JSON-RPC 2.0 request object."
        )
    head: dict[str, Any] = {"jsonrpc": "2.0"}
    if isinstance(message, Mapping) and "id" in message:
        number = message["id"]
        head["id"] = float(number) if isinstance(number, Decimal) else number
    params = _member(message, "params")
    result: dict[str, Any]
    match _member(message, "method"):
        case "server/discover":
            versions = [PROTOCOL_VERSION]
            result = {"supportedVersions": versions, "capabilities": CAPABILITIES, "serverInfo": SERVER}
        case "initialize":
            version = _member(params, "protocolVersion")
            result = {
                "protocolVersion": PROTOCOL_VERSION if version is None else version,
                "capabilities": CAPABILITIES,
                "serverInfo": SERVER,
            }
        case "ping":
            result = {}
        case "tools/list":
            result = {"tools": service.catalog()}
        case "tools/call":
            result = _call_tool(service, params)
        case _:
            if "id" not in head:
                return None
            return {**head, "error": {"code": -32601, "message": "Method not found"}}
    return {**head, "result": result}


def _answer_line(service: Tools, line: bytes) -> dict[str, Any] | None:
    try:
        message = service.read(line.decode("utf-8", "replace").strip())
        reply = answer(service, message)
    except Exception as error:
        failure = {"code": -32700, "message": str(error), "data": error_dict(error)}
        return {"jsonrpc": "2.0", "id": None, "error": failure}
    return reply if reply and "id" in reply else None


def serve_stdio(service: Tools, source: BinaryIO, target: BinaryIO) -> None:
    """One JSON message per line until the input closes. Notifications get no answer."""
    for line in source:
        if line.strip():
            reply = _answer_line(service, line)
            if reply is not None:
                target.write(dumps(reply).encode("utf-8") + b"\n")
                target.flush()
