"""Load the frozen answers of the original Lab and check they are the ones in the manifest."""

import gzip
import hashlib
import json
import struct
from functools import cache
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "fixtures"
MANIFEST = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))


@cache
def load(name: str) -> Any:
    raw = gzip.decompress((FOLDER / name).read_bytes())
    assert hashlib.sha256(raw).hexdigest() == MANIFEST["files"][name]["sha256_uncompressed"], name
    return json.loads(raw)


def from_bits(text: str) -> float:
    return struct.unpack(">d", bytes.fromhex(text))[0]


def to_bits(value: float) -> str:
    return struct.pack(">d", value).hex()
