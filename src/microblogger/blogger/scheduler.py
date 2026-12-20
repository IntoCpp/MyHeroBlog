"""Due times and the choice of the next entry (design §6.3, §16.5). Pure functions, no I/O."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.models import ChronicleEntry


def effective_origin(origin: datetime, time_adjustment: timedelta) -> datetime:
    """publishing.origin plus the lateness accumulated so far (BL-30)."""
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
