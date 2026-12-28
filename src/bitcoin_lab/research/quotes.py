"""Dated, sourced price quotes. Everything prospective starts from one."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from bitcoin_lab.compat.timestamps import parse_ms
from bitcoin_lab.domain.errors import LabError

_WEB = re.compile(r"https?://")


def read_time(text: str, field: str) -> int:
    """Milliseconds since 1970."""
    time = parse_ms(text)
    if time is None:
        raise LabError(
            "INVALID_TIMESTAMP",
            field,
            "Timestamp is not a valid ISO date/time",
            "Provide a sourced ISO-8601 UTC timestamp e.g. 2026-12-25T12:00:00Z.",
        )
    return time


def read_quote(quote: Mapping[str, Any]) -> Mapping[str, Any]:
    if not _WEB.match(quote["source_url"]):
        raise LabError(
            "INVALID_QUOTE",
            "quote",
            "Price must be positive in USD/BTC with a source URL.",
            "Provide a dated observed spot price with unit USD/BTC; "
            "do not pass an unrelated derivative quote.",
        )
    read_time(quote["as_of"], "quote.as_of")
    return quote
