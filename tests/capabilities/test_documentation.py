"""Every Python block in the guide runs as it stands, and every capability has one."""

import re
from pathlib import Path

import pytest

from bitcoin_lab.capabilities import CAPABILITIES

GUIDE = (Path(__file__).parents[2] / "docs/operations/capabilities.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"```python\n(.*?)```", GUIDE, re.DOTALL)


@pytest.mark.parametrize("block", BLOCKS, ids=lambda b: re.findall(r'run_capability\(\s*"(\w+)"', b)[0])
def test_block_runs(block: str) -> None:
    assert "assert " in block
    exec(compile(block, "capabilities.md", "exec"), {})  # noqa: S102


def test_every_capability_has_a_block() -> None:
    shown = {name for block in BLOCKS for name in re.findall(r'run_capability\(\s*"(\w+)"', block)}
    assert shown == set(CAPABILITIES)
