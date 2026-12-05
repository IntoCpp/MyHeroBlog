"""Due times and the choice of the next entry (design §6.3). Pure functions, no I/O."""

from datetime import datetime, timedelta

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.models import Chronicle, ChronicleEntry


def effective_origin(origin: datetime, time_adjustment: timedelta) -> datetime:
    """publishing.origin plus the lateness accumulated so far (BL-30)."""
    return origin + time_adjustment


def due_time(origin: datetime, entry: ChronicleEntry) -> datetime:
    """When an entry is due: the effective origin plus the entry's offset (BL-5)."""
    return origin + entry.publish_after


def next_entry(chronicle: Chronicle, ledger: LedgerFile) -> ChronicleEntry | None:
    """The first entry in chronicle order that is not published (BL-6, BL-13).

    Failed entries are returned too, so that they are retried. Nothing after an unpublished
    entry is considered, so entries are never skipped (BL-12).
    """
    for entry in chronicle.entries:
        if ledger.get(entry.entry_id).status != "published":
            return entry
    return None
