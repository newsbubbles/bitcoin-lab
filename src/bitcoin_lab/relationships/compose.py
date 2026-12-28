"""Chain relationships forward from known values, and report every disagreement."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

from bitcoin_lab.relationships.contract import Relationship, as_finite, refuse, resolve
from bitcoin_lab.relationships.evaluate import evaluate


class _Factor(NamedTuple):
    relationship: Relationship
    parameters: Any


def _shared_units(factors: Sequence[_Factor]) -> dict[str, str]:
    units: dict[str, str] = {}
    for relationship, _ in factors:
        for name, variable in [*relationship.inputs.items(), (relationship.output_name, relationship.output)]:
            if units.setdefault(name, variable.unit) != variable.unit:
                refuse(
                    "relationships",
                    f"Variable {name} has inconsistent unit contracts",
                    "Rename or explicitly convert variables before composing.",
                )
    return units


def _propose(factor: _Factor, values: Mapping[str, Any]) -> dict[str, Any]:
    relationship = factor.relationship
    out = evaluate(relationship, {k: values[k] for k in relationship.inputs}, factor.parameters)
    kept: dict[str, Any] = {k: out[k] for k in ("value", "unit", "scope", "as_of", "warning") if k in out}
    return {"factor": relationship.id, **kept}


def compose_relationships(x: Mapping[str, Any]) -> dict[str, Any]:
    factors = [_Factor(resolve(r["relationship"]), r.get("parameters")) for r in x["relationships"]]
    known = x["known"]
    units = _shared_units(factors)
    for name, datum in known.items():
        if name not in units:
            refuse("known." + name, "Unknown graph variable")
        if datum["unit"] != units[name]:
            refuse("known." + name, "Unit mismatch")
        as_finite(datum["value"], f"known.{name}.value")

    absolute, relative = x.get("absolute_tolerance", 1e-8), x.get("relative_tolerance", 1e-8)
    values: dict[str, Any] = dict(known)
    trace: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    waiting = list(factors)
    progress = True
    while waiting and progress:
        progress = False
        ready = [f for f in waiting if all(k in values for k in f.relationship.inputs)]
        waiting = [f for f in waiting if f not in ready]
        proposals: dict[str, list[dict[str, Any]]] = {}
        for factor in ready:
            proposals.setdefault(factor.relationship.output_name, []).append(_propose(factor, values))
        for name, offered in proposals.items():
            reference = values.get(name, offered[0])
            tolerance = max(absolute, abs(reference["value"]) * relative)
            if any(abs(p["value"] - reference["value"]) > tolerance for p in offered):
                conflicts.append(
                    {
                        "variable": name,
                        "known_or_first": reference,
                        "alternatives": offered,
                        "tolerance": tolerance,
                    }
                )
                continue
            if name not in values:
                keep = [k for k in ("value", "unit", "scope", "as_of") if k in reference]
                values[name] = {k: reference[k] for k in keep}
                progress = True
            trace.append(
                {
                    "variable": name,
                    "source_factors": [p["factor"] for p in offered],
                    "value": reference["value"],
                    "unit": reference["unit"],
                    "kind": "observed_check" if name in known else "derived",
                }
            )
    return {
        "consistent": not conflicts,
        "values": values,
        "trace": trace,
        "conflicts": conflicts,
        "unresolved": [
            {
                "factor": f.relationship.id,
                "missing_inputs": [k for k in f.relationship.inputs if k not in values],
            }
            for f in waiting
        ],
        "warning": "Conflicts make derived values provisional. "
        "Do not trust downstream results until reconciled."
        if conflicts
        else "Forward closure only. Consistency is not proof of causality; "
        "use solve_relationship for specific inverse steps.",
    }
