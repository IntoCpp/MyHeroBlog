"""The current time, in one place, so tests can pass a fixed clock instead (design §11, T-5)."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
