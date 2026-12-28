"""What a relationship is: named variables with units and bounds, and one safe arithmetic expression."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, NoReturn

from bitcoin_lab import data
from bitcoin_lab.compat.arithmetic import as_double
from bitcoin_lab.compat.text import display, normalize, utf16_length, utf16_prefix
from bitcoin_lab.domain.errors import LabError

OPERATORS: Mapping[str, int] = MappingProxyType(
    {
        "add": 2,
        "sub": 2,
        "mul": 2,
        "div": 2,
        "pow": 2,
        "min": 2,
        "max": 2,
        "log": 1,
        "exp": 1,
        "abs": 1,
        "neg": 1,
        "sqrt": 1,
    }
)
"""Every operator a relationship may use, with its number of arguments."""

MAX_NODES = 120
MAX_DEPTH = 16
_NAME = re.compile(r"[a-z][a-z0-9_]{0,79}")
_DEFAULT_HINT = "Inspect the relationship definition, use the declared variables and units, and retry."


def refuse(field: str, message: str, hint: str = _DEFAULT_HINT, code: str = "RELATIONSHIP_ERROR") -> NoReturn:
    raise LabError(code, field, message, hint)


def as_object(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        refuse(field, "Expected an object")
    return value


def as_finite(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        refuse(field, "Expected a finite number")
    number = as_double(value)
    if not math.isfinite(number):
        refuse(field, "Expected a finite number")
    return number


def as_name(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        refuse(field, "Invalid variable name", "Use lower-case ASCII snake_case.")
    return value


def _is_text(value: Any, longest: int) -> bool:
    return isinstance(value, str) and 0 < utf16_length(value) <= longest


@dataclass(frozen=True, slots=True)
class Variable:
    unit: str
    minimum: float
    maximum: float
    value: float | None = None
    """The default, for a coefficient that has one."""

    def contains(self, value: float) -> bool:
        return self.minimum <= value <= self.maximum


@dataclass(frozen=True, slots=True)
class Relationship:
    id: str
    version: str
    kind: str
    inputs: Mapping[str, Variable]
    parameters: Mapping[str, Variable]
    output_name: str
    output: Variable
    expression: Mapping[str, Any]
    public: Mapping[str, Any] = field(repr=False)
    """The whole definition as plain JSON, ready to show."""


def _variable(value: Any, field: str) -> Variable:
    d = as_object(value, field)
    if not _is_text(d.get("unit"), 70) or not _is_text(d.get("description"), 800):
        refuse(field, "Variable needs unit and description")
    minimum = as_finite(d.get("min"), field + ".min")
    maximum = as_finite(d.get("max"), field + ".max")
    if minimum > maximum:
        refuse(field, "Minimum exceeds maximum", "Swap the domain bounds.")
    return Variable(d["unit"], minimum, maximum)


def _parameter(value: Any, name: str) -> Variable:
    variable = _variable(value, "parameters." + name)
    if "value" not in value:
        return variable
    default = as_finite(value["value"], name + ".value")
    if not variable.contains(default):
        refuse(name, "Parameter value out of bounds")
    return Variable(variable.unit, variable.minimum, variable.maximum, default)


def _check_expression(expression: Any, names: set[str]) -> None:
    nodes = 0

    def visit(value: Any, depth: int) -> None:
        nonlocal nodes
        node = as_object(value, "expression")
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            refuse(
                "expression",
                "Expression too large",
                "Use smaller composable factors (max 120 nodes and 16 levels).",
            )
        if node.keys() == {"var"}:
            name = node["var"]
            if not isinstance(name, str) or name not in names:
                refuse(
                    "expression.var",
                    "Unknown input or parameter " + display(name),
                    "Declare the referenced variable in inputs or parameters.",
                )
            return
        if node.keys() == {"const"}:
            as_finite(node["const"], "expression.const")
            return
        operator, arguments = node.get("op"), node.get("args")
        if (
            node.keys() != {"op", "args"}
            or not isinstance(operator, str)
            or not isinstance(arguments, Sequence)
            or isinstance(arguments, str)
            or len(arguments) != OPERATORS.get(operator)
        ):
            refuse(
                "expression",
                "Invalid expression or operator",
                "Use {var:name}, {const:number}, or {op:name,args:[...]}. Allowed: " + ", ".join(OPERATORS),
            )
        for argument in arguments:
            visit(argument, depth + 1)

    visit(expression, 0)


def _builtin(spec: Mapping[str, Any]) -> Relationship:
    def variables(group: Mapping[str, Any]) -> Mapping[str, Variable]:
        return {k: Variable(d["unit"], d["min"], d["max"], d.get("value")) for k, d in group.items()}

    out = spec["output"]
    return Relationship(
        id=spec["id"],
        version=spec["version"],
        kind=spec["kind"],
        inputs=variables(spec["inputs"]),
        parameters=variables(spec.get("parameters", {})),
        output_name=out["name"],
        output=Variable(out["unit"], out["min"], out["max"]),
        expression=spec["expression"],
        public=spec,
    )


CATALOG: Mapping[str, Any] = MappingProxyType(normalize(data.load("relationships.json")))
BUILTINS: Mapping[str, Relationship] = MappingProxyType({r["id"]: _builtin(r) for r in CATALOG["builtins"]})


def _candidate(value: Any) -> Relationship:
    spec = as_object(value, "relationship")
    name = as_name(spec.get("id"), "relationship.id")
    if name in BUILTINS:
        refuse(
            "relationship.id",
            "Custom candidate uses a built-in id",
            "Choose a distinct custom id; built-ins cannot be shadowed.",
        )
    if (
        spec.get("kind") != "hypothesis"
        or not _is_text(spec.get("version"), 40)
        or not _is_text(spec.get("description"), 1500)
    ):
        refuse(
            "relationship",
            "Custom relationships require version, description and kind=hypothesis",
            "Use kind=hypothesis, version and description; "
            "empirical evidence doesn't make a user-supplied relation an identity.",
        )
    raw_inputs = as_object(spec.get("inputs"), "inputs")
    raw_parameters = {} if spec.get("parameters") is None else as_object(spec["parameters"], "parameters")
    if not 1 <= len(raw_inputs) <= 12 or len(raw_parameters) > 6:
        refuse("inputs", "Input/parameter count out of bounds", "Use 1–12 inputs and at most 6 parameters.")
    inputs = {as_name(k, "input name"): _variable(d, "inputs." + k) for k, d in raw_inputs.items()}
    parameters: dict[str, Variable] = {}
    for k, d in raw_parameters.items():
        if as_name(k, "parameter name") in inputs:
            refuse(k, "Parameter name overlaps input")
        parameters[k] = _parameter(d, k)
    raw_output = as_object(spec.get("output"), "output")
    output = _variable(raw_output, "output")
    output_name = as_name(raw_output.get("name"), "output.name")
    if output_name in inputs or output_name in parameters:
        refuse(
            "output.name",
            "Output overlaps input or coefficient",
            "Give the target a separate variable name to prevent label leakage.",
        )
    _check_expression(spec.get("expression"), {*inputs, *parameters})
    assumptions, provenance = spec.get("assumptions"), spec.get("provenance")
    public = {
        "id": name,
        "version": spec["version"],
        "kind": "hypothesis",
        "description": spec["description"],
        "inputs": raw_inputs,
        "parameters": raw_parameters,
        "output": raw_output,
        "expression": spec["expression"],
        "assumptions": [utf16_prefix(display(a), 800) for a in assumptions[:20]]
        if isinstance(assumptions, list)
        else [],
        "provenance": provenance[:20] if isinstance(provenance, list) else [],
        "validation": {
            "state": "candidate_unverified",
            "note": "Caller-supplied relation; no automatic promotion.",
        },
    }
    return Relationship(
        id=name,
        version=spec["version"],
        kind="hypothesis",
        inputs=inputs,
        parameters=parameters,
        output_name=output_name,
        output=output,
        expression=spec["expression"],
        public=public,
    )


def resolve(reference: Any) -> Relationship:
    """A built-in by its id, or a caller's own candidate after a full check."""
    if not isinstance(reference, str):
        return _candidate(reference)
    if reference not in BUILTINS:
        refuse(
            "relationship",
            "Unknown relationship " + reference,
            "Call list_relationships for built-ins or supply a declarative candidate specification.",
        )
    return BUILTINS[reference]
