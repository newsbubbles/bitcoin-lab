"""The 28 scenario parameters and 9 presets of the original Lab."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from bitcoin_lab import data
from bitcoin_lab.compat.text import number_text
from bitcoin_lab.domain.checks import exact_keys, failure, finite

MODEL_VERSION = "0.4.0"
"""Version of the economic model and its public contract. The package version is separate."""

INTEGER_PARAMETERS = frozenset({"days", "seed", "issuance", "rotation", "deposit"})


@dataclass(frozen=True, slots=True)
class ParameterSpec:
    label: str
    minimum: float
    maximum: float
    default: float
    unit: str


@dataclass(frozen=True, slots=True)
class Preset:
    label: str
    description: str
    values: Mapping[str, float]


MODEL_DESCRIPTION: Mapping[str, Any] = MappingProxyType(data.load("model.json"))

PARAMETERS: Mapping[str, ParameterSpec] = MappingProxyType(
    {
        name: ParameterSpec(d["label"], float(d["min"]), float(d["max"]), float(d["default"]), d["unit"])
        for name, d in MODEL_DESCRIPTION["parameters"].items()
    }
)
DEFAULTS: Mapping[str, float] = MappingProxyType({k: p.default for k, p in PARAMETERS.items()})
PRESETS: Mapping[str, Preset] = MappingProxyType(
    {
        name: Preset(
            p["label"],
            p["description"],
            MappingProxyType({k: float(v) for k, v in p["values"].items()}),
        )
        for name, p in MODEL_DESCRIPTION["presets"].items()
    }
)


def parameter_problem(name: str, value: float) -> str | None:
    """Why a number cannot be this parameter, in the original's words. The one rule for every caller."""
    spec = PARAMETERS[name]
    if not spec.minimum <= value <= spec.maximum:
        return f"{name} must be between {number_text(spec.minimum)} and {number_text(spec.maximum)}"
    if name in INTEGER_PARAMETERS and value != int(value):
        return name + " must be an integer"
    return None


def check_parameters(values: object) -> dict[str, float]:
    """A complete, valid parameter set, or a refusal. Start from ``DEFAULTS`` to fill the rest."""
    code = "INVALID_PARAMETERS"
    checked = exact_keys(values, PARAMETERS.keys(), "parameters", code)
    for name, value in checked.items():
        checked[name] = finite(value, f"parameters.{name}", code=code)
        if problem := parameter_problem(name, checked[name]):
            raise failure(f"parameters.{name}", problem, code)
    return checked
