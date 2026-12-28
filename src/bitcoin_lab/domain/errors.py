"""The one error type the Lab raises on purpose."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class LabError(Exception):
    """A refusal that says what was wrong, where, and what to do about it."""

    def __init__(
        self,
        code: str,
        field: Any,
        message: str,
        hint: str,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.field = field
        self.message = message
        self.hint = hint
        self.details = dict(details or {})

    def __reduce__(self) -> tuple[Any, ...]:
        """Lets the error cross a process boundary, where only ``args`` would be kept."""
        return type(self), (self.code, self.field, self.message, self.hint, self.details)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "field": self.field,
            "message": self.message,
            "hint": self.hint,
            "details": self.details,
        }


def error_dict(error: Exception) -> dict[str, Any]:
    """The public form of any failure. An unexpected one is reported, not hidden."""
    if isinstance(error, LabError):
        return error.to_dict()
    return {
        "code": "OPERATION_ERROR",
        "field": None,
        "message": str(error) or type(error).__name__,
        "hint": "Check input against describe_model, then retry. If it persists, report this failure.",
    }
