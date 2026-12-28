"""Work out a relationship's output from unit-tagged inputs."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from typing import Any

from bitcoin_lab.compat.fdlibm import exp, log
from bitcoin_lab.compat.powers import pow as power
from bitcoin_lab.compat.text import display, number_text
from bitcoin_lab.compat.timestamps import parse_ms
from bitcoin_lab.relationships.contract import (
    Relationship,
    Variable,
    as_finite,
    as_object,
    refuse,
    resolve,
)

_WEB = re.compile(r"https?://")
_SCOPED = frozenset({"market_value_identity", "realized_price_identity", "mvrv_identity"})

_APPLY: Mapping[str, Callable[..., float]] = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "div": lambda a, b: a / b if b else math.nan,
    "pow": power,
    "min": min,
    "max": max,
    "log": log,
    "exp": exp,
    "abs": abs,
    "neg": lambda a: -a,
    "sqrt": lambda a: math.sqrt(a) if a >= 0 else math.nan,
}


def calculate(expression: Mapping[str, Any], known: Mapping[str, float]) -> float:
    """Every step must be finite. A step that is not is refused, never carried on."""
    if "var" in expression:
        return known[expression["var"]]
    if "const" in expression:
        return float(expression["const"])
    result = _APPLY[expression["op"]](*[calculate(a, known) for a in expression["args"]])
    if not math.isfinite(result):
        refuse(
            "expression",
            "Nonfinite result or invalid mathematical domain",
            "Check zero divisors, log/square-root domain, range or overflow.",
        )
    return result


def check_source(datum: Mapping[str, Any], field: str) -> None:
    if "source_url" in datum and not (
        isinstance(datum["source_url"], str) and _WEB.match(datum["source_url"])
    ):
        refuse(field + ".source_url", "Invalid source URL")


def read_datum(datum: Any, variable: Variable, field: str) -> float:
    """A value whose unit, bounds, date and source are all acceptable."""
    d = as_object(datum, field)
    value = as_finite(d.get("value"), field + ".value")
    if d.get("unit") != variable.unit:
        received = display(d["unit"]) if "unit" in d else "undefined"
        refuse(
            field + ".unit",
            f"Unit mismatch: expected {variable.unit}, received {received}",
            "Convert upstream to the exact declared unit before calling the relation.",
        )
    if not variable.contains(value):
        refuse(
            field + ".value",
            "Value outside domain",
            f"Use data in [{number_text(variable.minimum)}, {number_text(variable.maximum)}] "
            f"{variable.unit} or define a separate, explicitly validated domain.",
        )
    if "as_of" in d and (not isinstance(d["as_of"], str) or parse_ms(d["as_of"]) is None):
        refuse(field + ".as_of", "Invalid timestamp", "Use a dated ISO observation timestamp.")
    check_source(d, field)
    return value


def read_parameters(relationship: Relationship, supplied: Any) -> dict[str, float]:
    given = as_object({} if supplied is None else supplied, "parameters")
    for name in given:
        if name not in relationship.parameters:
            refuse("parameters." + name, "Unknown coefficient")
    result = {}
    for name, variable in relationship.parameters.items():
        value = given.get(name)
        if value is None:
            value = variable.value
        if value is None:
            refuse(
                "parameters." + name,
                "Missing coefficient",
                "Supply a value or call fit_relationship.",
            )
        number = as_finite(value, "parameters." + name)
        if not variable.contains(number):
            refuse(
                "parameters." + name,
                "Coefficient outside bounds",
                f"Use {number_text(variable.minimum)} to {number_text(variable.maximum)}.",
            )
        result[name] = number
    return result


def read_inputs(
    relationship: Relationship, supplied: Any, parameters: Any, missing: str | None = None
) -> dict[str, float]:
    """Every declared input and coefficient by name, except ``missing``."""
    values = as_object(supplied, "values")
    for name in values:
        if name not in relationship.inputs:
            refuse(
                "values." + name,
                "Unknown input or leaked output",
                "Only supply declared inputs; held-out target must use the target field.",
            )
    known = {}
    for name, variable in relationship.inputs.items():
        if name == missing:
            if name in values:
                refuse(
                    "values." + name,
                    "Missing variable also supplied",
                    "Remove it from known values.",
                )
            continue
        if name not in values:
            refuse("values." + name, "Missing input")
        known[name] = read_datum(values[name], variable, "values." + name)
    return known | read_parameters(relationship, parameters)


def read_scope(relationship: Relationship, values: Mapping[str, Any]) -> dict[str, str]:
    """Market-value identities hold only inside one accounting scope at one moment."""
    if relationship.id not in _SCOPED:
        return {}
    rows = list(values.values())
    scopes = list(dict.fromkeys(r["scope"] for r in rows if r.get("scope")))
    dates = list(dict.fromkeys(r["as_of"] for r in rows if r.get("as_of")))
    if len(scopes) > 1 or len(dates) > 1:
        refuse(
            "values",
            "Incompatible supplied scopes or timestamps",
            "Use the same provider/universe/fixing for this identity; "
            "do not compose mismatched observations.",
            "SCOPE_MISMATCH",
        )
    result = {}
    if scopes:
        result["scope"] = scopes[0]
    if dates:
        result["as_of"] = dates[0]
    if any(not r.get("scope") or not r.get("as_of") for r in rows):
        result["warning"] = "Scope or timestamp unverified for one or more inputs."
    return result


def evaluate(relationship: Relationship, values: Any, parameters: Any = None) -> dict[str, Any]:
    scope = read_scope(relationship, as_object(values, "values"))
    value = calculate(relationship.expression, read_inputs(relationship, values, parameters))
    if not relationship.output.contains(value):
        refuse(
            "output",
            "Computed output outside declared domain",
            "Inspect extrapolation or incompatible inputs; don't clip silently.",
        )
    return {"name": relationship.output_name, "value": value, "unit": relationship.output.unit, **scope}


def evaluate_relationship(x: Mapping[str, Any]) -> dict[str, Any]:
    relationship = resolve(x["relationship"])
    parameters = read_parameters(relationship, x.get("parameters"))
    output = evaluate(relationship, x["values"], parameters)
    return {
        "relationship": {
            "id": relationship.id,
            "version": relationship.version,
            "kind": relationship.kind,
        },
        "parameters": parameters,
        "output": output,
        "validation": relationship.public["validation"],
        "assumptions": relationship.public["assumptions"],
    }
