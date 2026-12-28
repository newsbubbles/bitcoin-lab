"""Build receipts for operations and for single market days."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import fields
from typing import Any

from bitcoin_lab import __version__
from bitcoin_lab.compat.text import stable_dumps
from bitcoin_lab.domain.parameters import MODEL_VERSION
from bitcoin_lab.domain.state import PROFILE, Snapshot
from bitcoin_lab.engine.step import StepResult

RECEIPT_FORMAT = "bitcoin-lab/receipt/1"
LIMITATIONS: tuple[str, ...] = (
    "Coefficients and starting stocks are declared assumptions, not measured facts.",
    "Results describe this model only. They are not forecasts or market odds.",
    "The model has no cash: it does not check that a buyer can pay.",
    "Sources given by the caller are recorded, not verified.",
)


def digest(value: object) -> str:
    """SHA-256 of a JSON value. Key order does not matter; 1 and 1.0 are the same number."""
    return hashlib.sha256(stable_dumps(value).encode("utf-8", "surrogatepass")).hexdigest()


def _sealed(kind: str, body: Mapping[str, Any]) -> dict[str, Any]:
    content = {
        "format": RECEIPT_FORMAT,
        "kind": kind,
        "package_version": __version__,
        "model_version": MODEL_VERSION,
        "profile": PROFILE,
        **body,
        "limitations": list(LIMITATIONS),
    }
    return {"receipt_id": digest(content), **content}


def operation_receipt(name: str, arguments: object, result: object) -> dict[str, Any]:
    """Receipt for one operation call. ``result`` is what the operation returned, or its error."""
    return _sealed(
        "operation",
        {"operation": name, "input_sha256": digest(arguments), "result_sha256": digest(result)},
    )


def describe_step(result: StepResult) -> dict[str, Any]:
    """The full ledger of one day as plain JSON."""
    r = result.receipt
    ledger: dict[str, Any] = {f.name: getattr(r, f.name) for f in fields(r)}
    ledger["inputs"] = {f.name: getattr(r.inputs, f.name) for f in fields(r.inputs)}
    ledger["draws"] = list(r.draws)
    ledger["flows"] = [f._asdict() for f in r.flows]
    ledger["transfers"] = [t._asdict() for t in r.transfers]
    return ledger


def step_receipt(before: Snapshot, result: StepResult) -> dict[str, Any]:
    """Receipt for one market day. The next day's ``before_sha256`` equals this day's ``after_sha256``."""
    ledger = describe_step(result)
    return _sealed(
        "step",
        {
            "day": result.snapshot.state.day,
            "before_sha256": digest(before.to_dict()),
            "input_sha256": digest(ledger["inputs"]),
            "after_sha256": digest(result.snapshot.to_dict()),
            "ledger": ledger,
        },
    )
