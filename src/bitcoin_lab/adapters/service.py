"""What every transport shares: read a request, run the operation, stamp the time, write a log line."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from bitcoin_lab.capabilities import list_capabilities, run_capability
from bitcoin_lab.compat.text import dumps, legacy_fingerprint, loads, loads_exact, utf16_length
from bitcoin_lab.domain.errors import LabError, error_dict
from bitcoin_lab.domain.parameters import MODEL_VERSION
from bitcoin_lab.operations import execute_operation, list_operations

MAX_REQUEST_CHARACTERS = 100_000


def _now() -> datetime:
    return datetime.now(UTC)


def _no_log(_: str) -> None:
    return None


def read_json(raw: str, parse: Callable[[str], Any] = loads) -> Any:
    """Parse a request body. An empty body is an empty object."""
    if utf16_length(raw) > MAX_REQUEST_CHARACTERS:
        raise LabError(
            "REQUEST_TOO_LARGE", None, "Request too large", "Reduce the batch size or split the request."
        )
    if not raw:
        return {}
    try:
        return parse(raw)
    except ValueError as error:
        raise LabError(
            "INVALID_JSON",
            None,
            "Invalid JSON request",
            "Send a valid JSON object with Content-Type: application/json.",
        ) from error


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Tools(Protocol):
    """A set of named calls that a transport can offer."""

    def catalog(self) -> list[dict[str, Any]]: ...

    def read(self, raw: str) -> Any: ...

    def invoke(self, name: object, arguments: object) -> tuple[dict[str, Any], dict[str, str]]: ...


@dataclass(frozen=True, slots=True)
class Service:
    """Runs operations for a transport. The time goes into the envelope and the log, never the result."""

    clock: Callable[[], datetime] = _now
    log: Callable[[str], None] = _no_log

    def catalog(self) -> list[dict[str, Any]]:
        return list_operations()

    def read(self, raw: str) -> Any:
        return read_json(raw)

    def invoke(self, name: object, arguments: object) -> tuple[dict[str, Any], dict[str, str]]:
        """Return the result and the transport's receipt."""
        received = _stamp(self.clock())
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


@dataclass(frozen=True, slots=True)
class CapabilityService:
    """Runs capabilities for a transport. JSON numbers are read without loss."""

    clock: Callable[[], datetime] = _now
    log: Callable[[str], None] = _no_log

    def catalog(self) -> list[dict[str, Any]]:
        return list_capabilities()

    def read(self, raw: str) -> Any:
        return read_json(raw, loads_exact)

    def invoke(self, name: object, arguments: object) -> tuple[dict[str, Any], dict[str, str]]:
        """Return the result and the transport's receipt."""
        envelope = {"received_at": _stamp(self.clock())}
        shown = name if isinstance(name, str) else None
        try:
            result = run_capability(name, arguments)
        except Exception as error:
            code = error_dict(error)["code"]
            self.log(dumps({"capability": shown, "status": "error", **envelope, "error_code": code}))
            raise
        envelope |= {k: result[k] for k in ("input_sha256", "receipt_id")}
        self.log(dumps({"capability": shown, "status": "ok", **envelope}))
        return result, envelope
