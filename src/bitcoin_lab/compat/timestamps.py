"""ISO 8601 timestamps with the original's rules, minus its dependence on the machine it ran on.

Accepted: the ECMAScript date format, from ``YYYY`` to ``YYYY-MM-DDTHH:mm:ss.sss`` with ``Z`` or an offset.
A time with no offset is read as UTC. Prose dates are refused. See docs/migration/declared-differences.md.
"""

from __future__ import annotations

import re

_FORMAT = re.compile(
    r"(?P<year>[0-9]{4}|[+-][0-9]{6})(?:-(?P<month>[0-9]{2})(?:-(?P<day>[0-9]{2}))?)?"
    r"(?:T(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2})(?::(?P<second>[0-9]{2})(?:\.(?P<fraction>[0-9]+))?)?)?"
    r"(?P<zone>Z|[+-][0-9]{2}:[0-9]{2})?"
)
_LIMIT_MS = 8_640_000_000_000_000
_DAY_MS = 86_400_000


def _days_from_civil(year: int, month: int, day: int) -> int:
    """Days since 1970-01-01 in the proleptic Gregorian calendar."""
    year -= month <= 2
    era = year // 400
    year_of_era = year - era * 400
    day_of_year = (153 * ((month + 9) % 12) + 2) // 5 + day - 1
    return era * 146097 + year_of_era * 365 + year_of_era // 4 - year_of_era // 100 + day_of_year - 719468


def _civil_from_days(days: int) -> tuple[int, int, int]:
    days += 719468
    era = days // 146097
    day_of_era = days - era * 146097
    year_of_era = (day_of_era - day_of_era // 1460 + day_of_era // 36524 - day_of_era // 146096) // 365
    day_of_year = day_of_era - (365 * year_of_era + year_of_era // 4 - year_of_era // 100)
    shifted = (5 * day_of_year + 2) // 153
    month = shifted + 3 if shifted < 10 else shifted - 9
    return year_of_era + era * 400 + (month <= 2), month, day_of_year - (153 * shifted + 2) // 5 + 1


def parse_ms(text: object) -> int | None:
    """Milliseconds since 1970 in UTC, or None when the text is not a valid timestamp."""
    match = _FORMAT.fullmatch(text) if isinstance(text, str) else None
    if match is None or match["year"] == "-000000":
        return None
    month, day = int(match["month"] or 1), int(match["day"] or 1)
    hour, minute, second = (int(match[k] or 0) for k in ("hour", "minute", "second"))
    millisecond = int((match["fraction"] or "0")[:3].ljust(3, "0"))
    zone = match["zone"] or "Z"
    zone_hour, zone_minute = (0, 0) if zone == "Z" else (int(zone[1:3]), int(zone[4:6]))
    midnight = hour == 24 and minute == second == 0 and not int(match["fraction"] or 0)
    if not (1 <= month <= 12 and 1 <= day <= 31 and minute < 60 and second < 60 and zone_hour < 24):
        return None
    if zone_minute >= 60 or (hour > 23 and not midnight):
        return None
    # A day past the end of a short month rolls into the next month, as in the original.
    clock = ((hour * 60 + minute) * 60 + second) * 1000 + millisecond
    offset = (zone_hour * 60 + zone_minute) * 60_000 * (-1 if zone[0] == "-" else 1)
    total = _days_from_civil(int(match["year"]), month, day) * _DAY_MS + clock - offset
    return total if abs(total) <= _LIMIT_MS else None


def to_iso(milliseconds: int) -> str:
    """The same text as JavaScript's ``toISOString``."""
    days, clock = divmod(milliseconds, _DAY_MS)
    year, month, day = _civil_from_days(days)
    seconds, millisecond = divmod(clock, 1000)
    minutes, second = divmod(seconds, 60)
    hour, minute = divmod(minutes, 60)
    prefix = f"{year:04d}" if 0 <= year <= 9999 else f"{'-' if year < 0 else '+'}{abs(year):06d}"
    return f"{prefix}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}.{millisecond:03d}Z"
