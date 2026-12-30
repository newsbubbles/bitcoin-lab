"""Scoped calculations on real records, next to the frozen Lab and apart from it.

Each capability is a pure function: exact input, exact output, a receipt, and a refusal when the input
does not settle the answer. They do not touch the daily engine, and the 18 original operations do not
list them.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from bitcoin_lab.capabilities import funds, loans, miners, morpho, pools
from bitcoin_lab.capabilities.fields import refuse
from bitcoin_lab.capabilities.frame import Capability, evidence, run

__all__ = ["CAPABILITIES", "list_capabilities", "run_capability"]

CAPABILITIES: Mapping[str, Capability] = MappingProxyType(
    {c.name: c for family in (funds, miners, loans, pools, morpho) for c in family.CAPABILITIES}
)


def list_capabilities() -> list[dict[str, Any]]:
    """Name, purpose, input schema, limits and evidence of each capability."""
    return [
        {
            "name": c.name,
            "description": f"{c.about} {c.never}",
            "inputSchema": c.input.schema(),
            "method": c.method,
            "validation": c.validation,
            "evidence": dict(evidence(c.name)),
        }
        for c in CAPABILITIES.values()
    ]


def run_capability(name: object, arguments: object) -> dict[str, Any]:
    """Run one capability on plain JSON values. Raises ``LabError`` when it refuses."""
    chosen = CAPABILITIES.get(name) if isinstance(name, str) else None
    if chosen is None:
        refuse(
            "UNKNOWN_CAPABILITY", "name", "No capability has this name", "One of " + ", ".join(CAPABILITIES)
        )
    return run(chosen, arguments)
