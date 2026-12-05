"""Duration strings such as "0s", "12h", "1d" and datetime.timedelta values."""

import re
from datetime import timedelta

_PATTERN = re.compile(r"^(?P<value>\d+)(?P<unit>[smhd])$")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(text: str) -> timedelta:
    """Parse a whole-number duration with unit s, m, h or d. Raises ValueError otherwise."""
    if not isinstance(text, str):
        raise ValueError(f"duration must be a string, got {type(text).__name__}")
    match = _PATTERN.match(text.strip())
    if match is None:
        raise ValueError(
            f"invalid duration {text!r}; "
            "use a whole number with s, m, h or d (for example 0s, 12h, 1d)"
        )
    seconds = int(match["value"]) * _UNIT_SECONDS[match["unit"]]
    return timedelta(seconds=seconds)


def format_duration(delta: timedelta) -> str:
    """Format a non-negative timedelta using the largest unit that divides it exactly.

    Negative durations are rejected: the ledger never stores one (lateness is never negative).
    """
    total = int(delta.total_seconds())
    if total < 0:
        raise ValueError("negative durations cannot be formatted")
    if total == 0:
        return "0s"
    for unit in ("d", "h", "m", "s"):
        size = _UNIT_SECONDS[unit]
        if total % size == 0:
            return f"{total // size}{unit}"
    return f"{total}s"
