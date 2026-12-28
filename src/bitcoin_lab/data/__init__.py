"""Static contracts: parameters, presets, operation schemas and built-in relationships.

The JSON files were extracted from the original Lab by tools/legacy/extract_contract.py.
"""

import json
from importlib.resources import files
from typing import Any


def load(name: str) -> Any:
    return json.loads(files(__name__).joinpath(name).read_text(encoding="utf-8"))
