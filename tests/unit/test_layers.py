"""The layer table in docs/architecture, enforced."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2] / "src" / "bitcoin_lab"
ALLOWED = {
    "compat": set(),
    "data": set(),
    "domain": {"compat", "data"},
    "engine": {"domain", "compat"},
    "relationships": {"domain", "compat", "data"},
    "research": {"relationships", "engine", "domain", "compat"},
    "operations": {"research", "relationships", "engine", "domain", "compat", "data"},
    "receipts": {"engine", "domain", "compat"},
    "capabilities": {"domain", "compat", "data"},
    "adapters": {"operations", "receipts", "capabilities", "domain", "compat"},
}
IMPURE = {"os", "sys", "time", "socket", "http", "urllib", "random", "secrets", "subprocess", "threading"}
IMPURE |= {"logging", "pathlib", "asyncio", "uuid", "tempfile", "io", "shutil"}
FILES = sorted(p for p in ROOT.rglob("*.py") if p.parent != ROOT)


def imports(path: Path) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "use absolute imports"
            module = str(node.module)
            names += [f"{module}.{a.name}" for a in node.names] if module == "bitcoin_lab" else [module]
    return names


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_imports(path: Path) -> None:
    layer = path.relative_to(ROOT).parts[0]
    for name in imports(path):
        parts = name.split(".")
        if parts[0] == "bitcoin_lab":
            assert parts[1] in ALLOWED[layer] | {layer, "__version__"}, name
        elif layer != "adapters":
            assert parts[0] not in IMPURE, name


def test_every_layer_is_listed() -> None:
    assert {p.relative_to(ROOT).parts[0] for p in FILES} == set(ALLOWED)
