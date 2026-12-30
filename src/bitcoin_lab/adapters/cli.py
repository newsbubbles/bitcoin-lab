"""``bitcoin-lab``: run one operation, or serve all of them."""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from bitcoin_lab import __version__
from bitcoin_lab.adapters import http, mcp
from bitcoin_lab.adapters.service import CapabilityService, Service, read_json
from bitcoin_lab.capabilities import list_capabilities, run_capability
from bitcoin_lab.compat.text import dumps, loads_exact
from bitcoin_lab.domain.errors import LabError, error_dict
from bitcoin_lab.operations import execute_operation, list_operations
from bitcoin_lab.receipts import operation_receipt

USAGE = """\
bitcoin-lab                             list the operations and their schemas
bitcoin-lab OPERATION [JSON | -]        run one operation; - reads the JSON from standard input
bitcoin-lab --receipt OPERATION [JSON]  also return a receipt with input and result digests
bitcoin-lab serve                       HTTP API and MCP at /mcp, on 127.0.0.1 only (PORT, default 8787)
bitcoin-lab mcp                         MCP over standard input and output

bitcoin-lab capabilities                list the calculations on real records, apart from the operations
bitcoin-lab capabilities NAME [JSON|-]  run one; the answer has its own receipt
bitcoin-lab capabilities mcp            MCP over standard input and output, for the capabilities only

A refused request prints a structured error on standard error and exits with code 2."""


def _log(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def _serve_http() -> None:
    server = http.make_server(Service(log=_log), int(os.environ.get("PORT", http.DEFAULT_PORT)))
    print(f"Agent service (local only) http://{http.HOST}:{server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _run(name: str, raw: str | None, with_receipt: bool) -> Any:
    if name == "list_operations":
        return list_operations()
    text = sys.stdin.buffer.read().decode("utf-8-sig", "replace") if raw == "-" else raw
    arguments = read_json(text or "")
    result = execute_operation(name, arguments)
    if with_receipt:
        return {"receipt": operation_receipt(name, arguments, result), "result": result}
    return result


def _run_capability(name: str | None, raw: str | None) -> Any:
    if name is None:
        return list_capabilities()
    text = sys.stdin.buffer.read().decode("utf-8-sig", "replace") if raw == "-" else raw
    try:
        arguments = loads_exact(text or "{}")
    except ValueError as error:
        raise LabError("INVALID_JSON", None, "Invalid JSON request", "Send one JSON object.") from error
    return run_capability(name, arguments)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bitcoin-lab", usage=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("operation", nargs="?", default="list_operations")
    parser.add_argument("arguments", nargs="?")
    parser.add_argument("more", nargs="?")
    parser.add_argument("--receipt", action="store_true")
    parser.add_argument("--version", action="version", version=__version__)
    options = parser.parse_args(argv)
    if options.operation == "serve":
        _serve_http()
        return 0
    if options.operation == "mcp":
        mcp.serve_stdio(Service(log=_log), sys.stdin.buffer, sys.stdout.buffer)
        return 0
    chosen = options.operation == "capabilities"
    if options.more is not None and not chosen:
        parser.error(f"unrecognized arguments: {options.more}")
    if chosen and options.arguments == "mcp":
        mcp.serve_stdio(CapabilityService(log=_log), sys.stdin.buffer, sys.stdout.buffer)
        return 0
    try:
        if chosen:
            value: Any = _run_capability(options.arguments, options.more)
        else:
            value = _run(options.operation, options.arguments, options.receipt)
        stream, code = sys.stdout, 0
    except Exception as error:
        value, stream, code = {"error": error_dict(error)}, sys.stderr, 2
    stream.buffer.write(dumps(value, indent=2).encode("utf-8") + b"\n")
    stream.flush()
    return code


if __name__ == "__main__":
    sys.exit(main())
