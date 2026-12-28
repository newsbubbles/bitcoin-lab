"""The 28 scenario parameters and 9 presets of the original Lab."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from bitcoin_lab import data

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
