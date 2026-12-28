"""Write the package's static contract files from the frozen answers of the original Lab.

Usage: python tools/legacy/extract_contract.py
"""

import gzip
import json
from pathlib import Path

ROOT = Path(__file__).parents[2]
FROZEN = ROOT / "tests/parity/fixtures/contracts.json.gz"
TARGET = ROOT / "src/bitcoin_lab/data"


def write(name: str, value: object) -> None:
    text = json.dumps(value, indent=1, ensure_ascii=False) + "\n"
    (TARGET / name).write_text(text, encoding="utf-8", newline="\n")


contracts = {k: json.loads(v) for k, v in json.loads(gzip.decompress(FROZEN.read_bytes())).items()}
operations = contracts["list_operations"]
model = contracts["describe_model"]
if model["operation_catalog"] != operations:
    raise SystemExit("The model description and the operation list disagree")
model["operation_catalog"] = "operations.json"
write("operations.json", operations)
write("model.json", model)
write("relationships.json", contracts["list_relationships"])
