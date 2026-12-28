"""What every transport shares: read a request, run the operation, stamp the time, write a log line."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from bitcoin_lab.compat.text import dumps, legacy_fingerprint, loads, utf16_length
from bitcoin_lab.domain.errors import LabError, error_dict
from bitcoin_lab.domain.parameters import MODEL_VERSION
from bitcoin_lab.operations import execute_operation

MAX_REQUEST_CHARACTERS = 100_000


def _now() -> datetime:
    return datetime.now(UTC)


def _no_log(_: str) -> None:
    return None


def read_json(raw: str) -> Any:
    """Parse a request body. An empty body is an empty object."""
    if utf16_length(raw) > MAX_REQUEST_CHARACTERS:
        raise LabError(
            "REQUEST_TOO_LARGE", None, "Request too large", "Reduce the batch size or split the request."
        )
    if not raw:
        return {}
    try:
        return loads(raw)
    except ValueError as error:
        raise LabError(
            "INVALID_JSON",
            None,
            "Invalid JSON request",
            "Send a valid JSON object with Content-Type: application/json.",
        ) from error


@dataclass(frozen=True, slots=True)
class Service:
    """Runs operations for a transport. The time goes into the envelope and the log, never the result."""

    clock: Callable[[], datetime] = _now
    log: Callable[[str], None] = _no_log

    def invoke(self, name: object, arguments: object) -> tuple[dict[str, Any], dict[str, str]]:
        """Return the result and the transport's receipt."""
        received = self.clock().astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        envelope = {
            "received_at": received,
            "input_fingerprint": legacy_fingerprint({"name": name, "args": arguments}),
            "model_version": MODEL_VERSION,
        }
        try:
            result = execute_operation(name, arguments)
        except Exception as error:
            code = error_dict(error)["code"]
            self.log(dumps({"operation": name, "status": "error", **envelope, "error_code": code}))
            raise
        outcome = {"result_fingerprint": legacy_fingerprint(result)}
        self.log(dumps({"operation": name, "status": "ok", **envelope, **outcome}))
        return result, envelope
