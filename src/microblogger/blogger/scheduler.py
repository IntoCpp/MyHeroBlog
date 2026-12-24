"""Due times, the choice of the next entry, and the catch-up of missed entries (design §6.3,
§16.5, §18.2). Pure functions, no I/O; the current time is always passed in."""

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.models import ChronicleEntry


def effective_origin(origin: datetime, time_adjustment: timedelta) -> datetime:
    """publishing.origin plus the ledger's time adjustment: a fixed shift that only
    --shift-missed and --reset-ledger change (BL-30, BL-33)."""
    return origin + time_adjustment


def due_time(origin: datetime, entry: ChronicleEntry) -> datetime:
    """When an entry is due: the effective origin plus the entry's offset (BL-5)."""
    return origin + entry.publish_after


def _last_published_index(entries: Sequence[ChronicleEntry], ledger: LedgerFile) -> int:
    last = -1
    for index, entry in enumerate(entries):
        if ledger.get(entry.entry_id).status == "published":
            last = index
    return last


def next_entry(entries: Sequence[ChronicleEntry], ledger: LedgerFile) -> ChronicleEntry | None:
    """The first unpublished entry after the last published one (BL-6, BL-13, MC-29).

    entries are the publishable entries in chronicle order (blogger/selection.py). Failed entries
    are returned too, so that they are retried. Nothing after an unpublished entry is considered,
    so entries are never skipped (BL-12). Unpublished entries before the last published one were
    added in the past (a new or regenerated character); they wait for a reset (held_back).
    """
    for entry in entries[_last_published_index(entries, ledger) + 1 :]:
        if ledger.get(entry.entry_id).status != "published":
            return entry
    return None


def held_back(entries: Sequence[ChronicleEntry], ledger: LedgerFile) -> list[ChronicleEntry]:
    """Unpublished entries that come before the last published one (MC-29)."""
    last = _last_published_index(entries, ledger)
    return [
        entry
        for entry in entries[: max(last, 0)]
        if ledger.get(entry.entry_id).status != "published"
    ]


def is_missed(due: datetime, now: datetime, catch_up_after: timedelta) -> bool:
    """An unpublished entry due longer ago than catch_up_after is missed (BL-32)."""
    return due < now - catch_up_after


def last_published_at(ledger: LedgerFile) -> datetime | None:
    """The latest publish time recorded in the ledger, or None before the first publish."""
    times = [
        entry.published_at
        for entry in ledger.ledger.entries.values()
        if entry.status == "published" and entry.published_at is not None
    ]
    return max(times) if times else None


def catch_up_wait(
    now: datetime, last_published: datetime | None, spacing: timedelta
) -> datetime | None:
    """When the next missed entry may be published: None when it may go now, else the time
    (last publish + catch_up_spacing, BL-32)."""
    if last_published is None:
        return None
    ready = last_published + spacing
    return None if now >= ready else ready


def missed_entries(
    entries: Sequence[ChronicleEntry],
    ledger: LedgerFile,
    origin: datetime,
    now: datetime,
    catch_up_after: timedelta,
) -> list[ChronicleEntry]:
    """The missed entries from the next entry on, in order (BL-32). origin is the effective
    origin. Due times never decrease in chronicle order, so the list ends at the first entry
    that is not missed."""
    first = next_entry(entries, ledger)
    if first is None:
        return []
    result: list[ChronicleEntry] = []
    for entry in entries[entries.index(first) :]:
        if ledger.get(entry.entry_id).status == "published":
            continue
        if not is_missed(due_time(origin, entry), now, catch_up_after):
            break
        result.append(entry)
    return result


def catch_up_end(
    now: datetime, missed_count: int, spacing: timedelta, interval: timedelta
) -> datetime | None:
    """Estimated time of the last missed publish, for a caller that checks every interval
    (design §18.2): one missed entry per step, step = interval * ceil(spacing / interval), at
    least one interval. None when nothing is missed."""
    if missed_count <= 0:
        return None
    checks = max(1, math.ceil(spacing / interval)) if interval > timedelta(0) else 1
    return now + (missed_count - 1) * interval * checks
