"""Every frozen operation call: the same JSON text, or the same refusal, as the original."""

from typing import Any

import pytest
from fixtures import load

from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.errors import error_dict
from bitcoin_lab.operations import execute_operation, list_operations

DECLARED_DIFFERENCES: dict[str, str] = {}
"""Frozen case id to the declared difference that explains it."""


def outcome(case: dict[str, Any]) -> tuple[bool, str]:
    try:
        arguments = [case["args"]] if "args" in case else []
        return True, dumps(execute_operation(case["operation"], *arguments))
    except Exception as error:
        return False, dumps(error_dict(error))


@pytest.mark.parametrize("case", load("operations.json.gz"), ids=lambda c: c["id"])
def test_operation(case: dict[str, Any]) -> None:
    same = outcome(case) == (case["ok"], case["text"])
    assert same == (case["id"] not in DECLARED_DIFFERENCES)


@pytest.mark.parametrize("name", ["list_operations", "describe_model", "list_relationships"])
def test_contract(name: str) -> None:
    result = list_operations() if name == "list_operations" else execute_operation(name)
    assert dumps(result) == load("contracts.json.gz")[name]
