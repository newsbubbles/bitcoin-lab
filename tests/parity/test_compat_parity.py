"""The number, text, date and random rules, against values taken from the original's runtime."""

import json
import math

import pytest
from fixtures import from_bits, load, to_bits

from bitcoin_lab.compat import fdlibm
from bitcoin_lab.compat.powers import pow as js_pow
from bitcoin_lab.compat.rng import DrawStream
from bitcoin_lab.compat.text import legacy_fingerprint, normalize, number_text
from bitcoin_lab.compat.timestamps import parse_ms, to_iso

# Accepted by the original's JavaScript engine but not ISO 8601. Declared difference D-1.
NOT_ISO = {
    "-000000-01-01",
    "2026-12-25 12:00:00",
    "2026-12-25 12:00:00Z",
    "Dec 25 2026",
    "25 December 2026 12:00 UTC",
    "12/25/2026",
    "2026/12/25",
    "2026-1-5",
    "2026-12-25T12:00:00+0530",
    "2026-12-25t12:00:00z",
    " 2026-12-25",
    "2026-12-25 ",
    "1",
    "Fri, 25 Dec 2026 12:00:00 GMT",
}


def same(got: float, want: float) -> bool:
    return (math.isnan(got) and math.isnan(want)) or to_bits(got) == to_bits(want)


@pytest.mark.parametrize("name", ["exp", "log", "square"])
def test_math_is_bit_exact(name: str) -> None:
    function = {"square": lambda x: x * x}.get(name) or getattr(fdlibm, name)
    wrong = []
    for *arguments, want in load("math.json.gz")[name]:
        values = [from_bits(a) for a in arguments]
        if not same(function(*values), from_bits(want)):
            wrong.append((values, function(*values), from_bits(want)))
    assert not wrong, f"{len(wrong)} wrong, first {wrong[:5]}"


def test_pow() -> None:
    """Equal on every frozen case. Elsewhere the last bit can differ: declared difference D-2."""
    for x, y, want in (map(from_bits, row) for row in load("math.json.gz")["pow"]):
        assert same(js_pow(x, y), want), (x, y)


def test_number_text() -> None:
    assert not [(b, t) for b, t in load("text.json.gz")["numbers"] if number_text(from_bits(b)) != t]


def test_fingerprints() -> None:
    for case in load("text.json.gz")["json"]:
        assert legacy_fingerprint(normalize(json.loads(case["value"]))) == case["stable_fingerprint"], case


def test_random_draws() -> None:
    for seed, draws in load("text.json.gz")["rng"]:
        stream = DrawStream(seed)
        assert [stream() for _ in draws] == draws


def test_dates() -> None:
    differ = {text for text, ms, _ in load("text.json.gz")["dates"] if parse_ms(text) != ms}
    assert differ == NOT_ISO
    for text, ms, iso in load("text.json.gz")["dates"]:
        if ms is not None and text not in NOT_ISO:
            assert to_iso(ms) == iso
