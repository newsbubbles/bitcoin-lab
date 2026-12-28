"""Solve a relationship backwards for one missing input, and say when that is not possible."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from typing import Any

from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.relationships.contract import refuse, resolve
from bitcoin_lab.relationships.evaluate import calculate, read_datum, read_inputs, read_scope

BISECTIONS = 90
MAX_CANDIDATES = 32
MAX_FLAT_INTERVALS = 12


def _is_finite(value: Any) -> bool:
    return isinstance(value, float) and math.isfinite(value)


class _Search:
    """A grid over the interval, then bisection wherever the residual changes sign."""

    def __init__(
        self, residual: Callable[[float], float], low: float, high: float, points: int, tolerance: float
    ) -> None:
        self.residual = residual
        self.tolerance = tolerance
        self.apart = max(1e-12, (high - low) * 1e-8)
        self.roots: list[tuple[float, float]] = []
        self.flat: list[list[float]] = []
        self.invalid = 0
        places = [low + (high - low) * i / points for i in range(points + 1)]
        self.grid = [(v, residual(v)) for v in places]

    def _add(self, value: float) -> None:
        residual = self.residual(value)
        if (
            math.isfinite(residual)
            and abs(residual) <= self.tolerance
            and not any(abs(v - value) <= self.apart for v, _ in self.roots)
        ):
            self.roots.append((value, residual))

    def _bisect(self, a: float, b: float, at_a: float) -> None:
        for _ in range(BISECTIONS):
            middle = a + (b - a) / 2
            at_middle = self.residual(middle)
            if not math.isfinite(at_middle):
                self.invalid += 1
                return
            if abs(at_middle) <= self.tolerance or middle in (a, b):
                self._add(middle)
                return
            if at_a * at_middle <= 0:
                b = middle
            else:
                a, at_a = middle, at_middle

    def run(self) -> None:
        for i, (value, residual) in enumerate(self.grid):
            if not math.isfinite(residual):
                self.invalid += 1
                continue
            solved = abs(residual) <= self.tolerance
            if solved:
                self._add(value)
            if i + 1 == len(self.grid) or not math.isfinite(self.grid[i + 1][1]):
                continue
            next_value, next_residual = self.grid[i + 1]
            if solved and abs(next_residual) <= self.tolerance:
                self.flat.append([value, next_value])
            elif residual * next_residual < 0:
                self._bisect(value, next_value, residual)
        self.roots.sort(key=lambda r: r[0])

    @property
    def status(self) -> str:
        if self.flat:
            return "underdetermined_in_sample"
        if len(self.roots) > 1:
            return "multiple_candidates"
        return "one_bracketed_candidate" if self.roots else "no_bracketed_solution"


def solve_relationship(x: Mapping[str, Any]) -> dict[str, Any]:
    relationship = resolve(x["relationship"])
    missing = x["missing"]
    if missing not in relationship.inputs:
        refuse("missing", "Unknown missing input", "Choose one of " + ", ".join(relationship.inputs))
    read_scope(relationship, {**x["values"], "target": x["target"]})
    target = read_datum(x["target"], relationship.output, "target")
    known = read_inputs(relationship, x["values"], x.get("parameters"), missing)
    variable = relationship.inputs[missing]
    interval = x.get("range", [variable.minimum, variable.maximum])
    if (
        len(interval) != 2
        or not all(_is_finite(v) for v in interval)
        or interval[0] < variable.minimum
        or interval[1] > variable.maximum
        or interval[0] >= interval[1]
    ):
        refuse(
            "range",
            "Invalid inverse search interval",
            "Give finite ascending [minimum, maximum] within declared domain.",
        )
    points = x.get("grid_points", 128.0)
    tolerance = x.get("tolerance", max(1e-8, abs(target) * 1e-8))
    if points != int(points) or not 16 <= points <= 512 or not math.isfinite(tolerance) or tolerance <= 0:
        refuse(
            "grid_points/tolerance",
            "Invalid inverse resolution",
            "Use 16–512 grid points and positive output-unit tolerance.",
        )

    def residual(value: float) -> float:
        try:
            output = calculate(relationship.expression, {**known, missing: value})
        except LabError:
            return math.nan
        return output - target if relationship.output.contains(output) else math.nan

    search = _Search(residual, interval[0], interval[1], int(points), tolerance)
    if not any(math.isfinite(r) for _, r in search.grid):
        return {
            "relationship_id": relationship.id,
            "missing": missing,
            "status": "invalid_domain",
            "candidates": [],
            "hint": "Try a narrower admissible interval; no valid expression outputs in sampled range.",
        }
    search.run()
    return {
        "relationship_id": relationship.id,
        "version": relationship.version,
        "kind": relationship.kind,
        "missing": missing,
        "status": search.status,
        "range": interval,
        "candidates": [
            {"value": v, "unit": variable.unit, "residual": r} for v, r in search.roots[:MAX_CANDIDATES]
        ],
        "candidate_count": len(search.roots),
        "flat_intervals": search.flat[:MAX_FLAT_INTERVALS],
        "invalid_grid_points": search.invalid,
        "tolerance": tolerance,
        "hint": "This is a numerical candidate, not proof of global identifiability. "
        "Test other constraints and intervals."
        if search.status == "one_bracketed_candidate"
        else "Adjust interval or add independent constraints; do not force a unique estimate.",
        "limitations": "A finite grid may miss tangent roots or narrow/discontinuous branches. "
        "No global uniqueness claim.",
    }
