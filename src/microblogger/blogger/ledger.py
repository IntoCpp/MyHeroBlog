"""The publication ledger: what was published, what failed, and the time adjustment (design §6.6).

Entries that are not in the file are unpublished. The ledger is saved after every entry
outcome, so a crash loses at most the post in flight (BL-7, BL-16).
"""

from datetime import datetime, timedelta
from pathlib import Path

from microblogger.common.errors import FileMissingError, LedgerMismatchError
from microblogger.common.files import load_yaml, save_yaml_atomic
from microblogger.common.models import Ledger, LedgerEntry


class LedgerFile:
    def __init__(self, path: Path, ledger: Ledger) -> None:
        self.path = Path(path)
        self.ledger = ledger

    @classmethod
    def load(cls, path: Path, story_id: str) -> "LedgerFile":
        """Load an existing ledger. Refuses a ledger that belongs to another story (BL-3)."""
        path = Path(path)
        if not path.is_file():
            raise FileMissingError(f"publication ledger not found: {path}")
        ledger = load_yaml(path, Ledger)
        _check_story(ledger, story_id, path)
        return cls(path, ledger)

    @classmethod
    def load_or_create(cls, path: Path, story_id: str) -> "LedgerFile":
        """Load the ledger, or start an empty one. A new ledger is saved on the first outcome."""
        path = Path(path)
        if path.is_file():
            return cls.load(path, story_id)
        return cls(path, Ledger(schema_version=1, story_id=story_id))

    @property
    def story_id(self) -> str:
        return self.ledger.story_id

    @property
    def time_adjustment(self) -> timedelta:
        return self.ledger.time_adjustment

    def get(self, entry_id: str) -> LedgerEntry:
        """The recorded state of an entry. An entry that is not recorded is unpublished."""
        return self.ledger.entries.get(entry_id, LedgerEntry())

    def mark_published(
        self,
        entry_id: str,
        platform: str,
        post_id: str | None,
        published_at: datetime,
        attempts: int,
        cid: str | None = None,
        character: str | None = None,
    ) -> None:
        previous = self.get(entry_id)
        self.ledger.entries[entry_id] = LedgerEntry(
            status="published",
            published_at=published_at,
            platform=platform,
            character=character,
            platform_post_id=post_id,
            platform_post_cid=cid,
            attempts=previous.attempts + attempts,
            last_error=None,
            error_permanent=False,
        )

    def mark_failed(self, entry_id: str, message: str, permanent: bool, attempts: int) -> None:
        previous = self.get(entry_id)
        self.ledger.entries[entry_id] = LedgerEntry(
            status="failed",
            published_at=None,
            platform=previous.platform,
            character=previous.character,
            platform_post_id=None,
            attempts=previous.attempts + attempts,
            last_error=message,
            error_permanent=permanent,
        )

    def clear_failure(self, entry_id: str) -> None:
        """Set a failed entry back to unpublished, so the next run posts it again.

        The attempt count is kept as a record; the stored error is cleared. The operator calls
        this (through publish_until_done.py) after fixing the cause of a permanent failure.
        """
        self.ledger.entries[entry_id] = self.get(entry_id).model_copy(
            update={"status": "unpublished", "last_error": None, "error_permanent": False}
        )

    def mark_deleted(self, entry_id: str, deleted_at: datetime) -> None:
        """Record that --delete-posts removed this entry's post. The entry stays published."""
        self.ledger.entries[entry_id] = self.get(entry_id).model_copy(
            update={"deleted_at": deleted_at}
        )

    def undeleted_post_ids(self) -> list[str]:
        """Entries that still have a post on the platform, in ledger order."""
        return [entry_id for entry_id in self.ledger.entries if needs_deletion(self.get(entry_id))]

    def add_time_adjustment(self, shift: timedelta) -> None:
        """Move the rest of the story later by shift (--shift-missed, BL-33). A publish never
        calls this (BL-30). A negative shift means a clock problem."""
        if shift < timedelta(0):
            raise ValueError("a time shift cannot be negative; check the clock")
        self.ledger.time_adjustment += shift

    def reset(self) -> None:
        """Restore a first-run state (BL-27). Entries are kept, their outcomes are cleared."""
        for entry_id in list(self.ledger.entries):
            self.ledger.entries[entry_id] = LedgerEntry()
        self.ledger.time_adjustment = timedelta(0)

    def save(self) -> None:
        save_yaml_atomic(self.path, self.ledger)


def needs_deletion(entry: LedgerEntry) -> bool:
    """True when the entry has a post that --delete-posts has not removed yet."""
    return entry.platform_post_id is not None and entry.deleted_at is None


def _check_story(ledger: Ledger, story_id: str, path: Path) -> None:
    if ledger.story_id != story_id:
        raise LedgerMismatchError(
            f"{path.name} belongs to story '{ledger.story_id}', but the chronicle is for "
            f"'{story_id}'. Use a different project folder or remove the ledger."
        )
