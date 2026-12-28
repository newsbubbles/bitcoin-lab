"""Whatever arrives, an operation answers with plain JSON or refuses with a structured error."""

import copy
import gzip
import json
import math
import random
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bitcoin_lab.adapters.http import respond
from bitcoin_lab.adapters.service import Service
from bitcoin_lab.compat.text import dumps
from bitcoin_lab.domain.errors import LabError
from bitcoin_lab.operations import OPERATIONS, execute_operation
from mutate import change

settings.register_profile("fixed", derandomize=True, deadline=None, max_examples=150)
settings.load_profile("fixed")

scalars = st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=8)
json_values = st.recursive(
    scalars,
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner, max_size=4),
    max_leaves=12,
)
LIGHT = sorted(set(OPERATIONS) - {"check_invariants"})


def like(schema: dict[str, Any], depth: int = 0) -> st.SearchStrategy[Any]:
    """Values near a schema: often right, sometimes wrong, so checks behind validation are reached too."""
    if "enum" in schema:
        good = st.sampled_from(schema["enum"])
    elif "anyOf" in schema or depth > 4:
        good = st.sampled_from(["market_value_identity", "mvrv_identity", {"id": "x"}])
    else:
        kind = schema.get("type")
        if kind in ("number", "integer"):
            low, high = schema.get("minimum", -1e6), schema.get("maximum", 1e6)
            good = st.integers(math.ceil(low), max(math.ceil(low), math.floor(min(high, low + 30))))
        elif kind == "string":
            good = st.sampled_from(["2026-12-25T12:00:00Z", "https://example.com/a", "x", ""])
        elif kind == "boolean":
            good = st.booleans()
        elif kind == "array":
            low = schema.get("minItems", 0)
            good = st.lists(like(schema.get("items", {}), depth + 1), min_size=low, max_size=low + 2)
        else:
            fields = {k: like(v, depth + 1) for k, v in schema.get("properties", {}).items()}
            needed = set(schema.get("required", ()))
            good = st.fixed_dictionaries(
                {k: v for k, v in fields.items() if k in needed},
                optional={k: v for k, v in fields.items() if k not in needed},
            )
    return st.integers(0, 24).flatmap(lambda n: scalars if n == 0 else good)


def check_answer(name: str, arguments: Any) -> None:
    before = copy.deepcopy(arguments)
    try:
        result = execute_operation(name, arguments)
    except LabError as error:
        assert error.code and error.message and error.hint
        dumps(error.to_dict())
    else:
        assert json.loads(dumps(result)) == result
    assert repr(arguments) == repr(before), "the caller's data changed"


@pytest.mark.parametrize("name", LIGHT)
def test_any_json(name: str) -> None:
    @given(json_values)
    def check(arguments: Any) -> None:
        check_answer(name, arguments)

    check()


@pytest.mark.parametrize("name", LIGHT)
def test_almost_right_arguments(name: str) -> None:
    @given(like(dict(OPERATIONS[name].schema)))
    @settings(max_examples=40)
    def check(arguments: Any) -> None:
        check_answer(name, arguments)

    check()


FROZEN = Path(__file__).parents[1] / "parity/fixtures/operations.json.gz"
ANSWERED = [
    c for c in json.loads(gzip.decompress(FROZEN.read_bytes())) if c["ok"] and len(c["text"]) < 40_000
]


@pytest.mark.parametrize("name", LIGHT)
def test_small_changes_to_working_calls(name: str) -> None:
    """These get past validation, so the calculations behind it meet unusual numbers too."""
    working = [c.get("args", {}) for c in ANSWERED if c["operation"] == name] or [{"extra": 1}]
    pick = random.Random(name)
    for _ in range(60):
        arguments = copy.deepcopy(pick.choice(working))
        for _ in range(pick.choice([1, 1, 2])):
            change(pick, arguments)
        check_answer(name, arguments)


def number_places(value: Any) -> list[tuple[Any, Any]]:
    """Every object or list that holds a number, with the key it is under."""
    if not isinstance(value, (dict, list)):
        return []
    items = list(value.items() if isinstance(value, dict) else enumerate(value))
    here = [(value, k) for k, v in items if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return here + [place for _, v in items for place in number_places(v)]


@pytest.mark.parametrize("name", LIGHT)
def test_an_integer_too_large_for_a_double(name: str) -> None:
    """In every place that holds a number, in the shortest working calls. Python alone can send these."""
    working = [c.get("args", {}) for c in ANSWERED if c["operation"] == name]
    for original in sorted(working, key=lambda a: len(json.dumps(a)))[:4]:
        for place in range(len(number_places(original))):
            for huge in (10**400, -(10**400)):
                arguments = copy.deepcopy(original)
                holder, key = number_places(arguments)[place]
                holder[key] = huge
                check_answer(name, arguments)
    check_answer(name, {"extra": 10**400})


@given(
    st.text(max_size=60) | json_values.map(dumps), st.sampled_from(["/mcp", "/api/v1/run", "/api/v1/sweep"])
)
def test_any_request_body(body: str, path: str) -> None:
    reply = respond(Service(), "POST", path, body)
    assert reply.status in (200, 202, 400)
    if reply.text:
        json.loads(reply.text)


@pytest.mark.parametrize("path", ["/mcp", "/api/v1/run", "/api/v1/relationships/evaluate"])
@pytest.mark.parametrize("depth", [500, 2_000, 49_000])
def test_very_deep_json_is_refused(path: str, depth: int) -> None:
    for body in ("[" * depth + "]" * depth, '{"scenario":' * (depth // 7) + "1" + "}" * (depth // 7)):
        reply = respond(Service(), "POST", path, body)
        assert reply.status in (202, 400)


def test_reordered_keys_give_the_same_market() -> None:
    overrides = {"etf": 100, "depth": 300, "noise": 0.02, "seed": 9, "days": 20}
    names = list(overrides)
    expected = execute_operation("run_scenario", {"scenario": {"overrides": overrides}})["result"]
    for shuffle in range(5):
        random.Random(shuffle).shuffle(names)
        arguments = {"scenario": {"overrides": {n: overrides[n] for n in names}}}
        assert execute_operation("run_scenario", arguments)["result"] == expected
