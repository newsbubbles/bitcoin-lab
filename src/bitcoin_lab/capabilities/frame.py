"""What every capability shares: read the input strictly, calculate, and say what the answer rests on."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from bitcoin_lab import __version__, data
from bitcoin_lab.capabilities.fields import Field, Group, Moment, Text, invalid, refuse
from bitcoin_lab.capabilities.numbers import MAX_PLACES, PLACES, wire
from bitcoin_lab.domain.errors import LabError

FORMAT = "bitcoin-lab/capability/1"
CLASSES = ("exact_protocol", "exact_accounting", "conditional_bounds", "empirical_estimator")
ROUNDING = (
    f"A number that ends within {MAX_PLACES} decimal places is written in full. The numbers named in rounded "
    f"do not end there. They are rounded to {PLACES} decimal places or {PLACES} significant digits, "
    "whichever is finer. The ends of a range are rounded outward."
)
COMMON: Mapping[str, Field] = {
    "source": Text("Where the numbers come from. It is recorded, not verified."),
    "observed_at": Moment("When the facts were true, in UTC."),
    "available_at": Moment("When a reader could first know them, in UTC. Never before observed_at."),
}


@dataclass(frozen=True, slots=True)
class Finding:
    """What a calculation returns. ``unresolved`` names each thing that the input could not settle."""

    output: Mapping[str, Any]
    scope: Mapping[str, Any]
    assumptions: Sequence[str] = ()
    unresolved: Sequence[str] = ()
    coverage: Mapping[str, Any] = field(default_factory=dict)
    residual: Any = None


@dataclass(frozen=True, slots=True)
class Capability:
    name: str
    version: int
    validation: str
    about: str
    never: str
    """What the answer must not be used for."""
    input: Group
    work: Callable[[dict[str, Any]], Finding]

    @property
    def method(self) -> str:
        return f"{self.name}/{self.version}"


def capability(
    name: str,
    *,
    validation: str,
    about: str,
    never: str,
    fields: Mapping[str, Field],
    work: Callable[[dict[str, Any]], Finding],
    optional: Sequence[str] = (),
    version: int = 1,
) -> Capability:
    if validation not in CLASSES:
        raise ValueError(validation)
    group = Group(about, {**fields, **COMMON}, frozenset(optional))
    return Capability(name, version, validation, about, never, group, work)


MAX_DEPTH = 40
MAX_INTEGER_BITS = 1024


def canonical(value: Any, path: str = "$", depth: int = 0) -> Any:
    """Numbers as text, so that 5 and "5" are the same input and no large integer loses digits."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int) and value.bit_length() > MAX_INTEGER_BITS:
        invalid(path, "The integer is far too large", "a number with at most 78 digits before the point")
    if isinstance(value, Decimal):
        return format(value, "f") if value.is_finite() and abs(value.adjusted()) < 1000 else str(value)
    if isinstance(value, (int, float)):
        return repr(value)
    if depth > MAX_DEPTH:
        invalid(path, "The input is nested too deeply", f"at most {MAX_DEPTH} levels")
    if isinstance(value, Mapping) and all(isinstance(k, str) for k in value):
        return {k: canonical(v, f"{path}.{k}", depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [canonical(v, f"{path}[{i}]", depth + 1) for i, v in enumerate(value)]
    return invalid(path, f"{type(value).__name__} is not a JSON value", "plain JSON values only")


def digest(value: Any) -> str:
    """SHA-256 of the canonical JSON text with sorted keys."""
    text = json.dumps(canonical(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


EVIDENCE: Mapping[str, Any] = data.load("evidence.json")


def evidence(name: str) -> Mapping[str, Any]:
    """What this calculation was checked against. Without a check on real data it is provisional."""
    return {"status": "provisional", "checks": [], **EVIDENCE.get(name, {})}


def run(chosen: Capability, arguments: Any) -> dict[str, Any]:
    """The answer with its receipt. The same input always gives the same answer and the same receipt."""
    input_sha256 = None
    try:
        input_sha256 = digest(arguments)
        values = chosen.input.read(arguments, "$")
        if values["available_at"] < values["observed_at"]:
            refuse(
                "CLOCK_MISMATCH",
                "$.available_at",
                "The facts were available before they were observed",
                "Give the time when a reader could first know the facts.",
            )
        finding = chosen.work(values)
    except LabError as error:
        stamp = {"capability": chosen.name, "method": chosen.method, "input_sha256": input_sha256}
        error.details = {**error.details, **stamp}
        raise
    proof = evidence(chosen.name)
    rounded: list[str] = []
    output = wire(finding.output, rounded, "$.output")
    residual = wire(finding.residual, rounded, "$.residual")
    body: dict[str, Any] = {
        "format": FORMAT,
        "capability": chosen.name,
        "method": chosen.method,
        "package_version": __version__,
        "validation": {"class": chosen.validation, "status": proof["status"], "never": chosen.never},
        "scope": wire(finding.scope),
        "source": values["source"],
        "observed_at": arguments["observed_at"],
        "available_at": arguments["available_at"],
        "assumptions": list(finding.assumptions),
        "output": output,
        "residual": residual,
        "coverage": wire(finding.coverage),
        "unresolved": list(finding.unresolved),
        "rounding": ROUNDING,
        "rounded": rounded,
        "input_sha256": input_sha256,
        "output_sha256": digest(output),
        "evidence_sha256": digest(proof),
    }
    return {**body, "receipt_id": digest(body)}
