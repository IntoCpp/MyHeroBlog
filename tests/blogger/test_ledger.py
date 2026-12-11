from datetime import datetime, timedelta, timezone

import pytest

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.errors import FileMissingError, LedgerMismatchError
from microblogger.common.files import load_yaml
from microblogger.common.models import Ledger

PUBLISHED_AT = datetime(2026, 12, 10, 8, 0, 5, tzinfo=timezone.utc)


def test_round_trip_keeps_outcomes_and_time_adjustment(tmp_path):
    """Checks that a ledger saved to disk and loaded again keeps every recorded outcome.

    Expected: the published and failed states, the post id, the publish time, the attempt count
    and the time adjustment all survive the save and load.
    If it fails: LedgerFile.save() or the Ledger model drops a field.
    """
    path = tmp_path / "publication-ledger.yaml"
    ledger = LedgerFile.load_or_create(path, "story-1")
    ledger.mark_published("e-0001", "bluesky", "at://post/1", PUBLISHED_AT, attempts=1)
    ledger.mark_failed("e-0002", "network: timeout", permanent=False, attempts=3)
    ledger.add_time_adjustment(timedelta(seconds=5))
    ledger.save()

    reloaded = LedgerFile.load(path, "story-1")

    assert reloaded.get("e-0001").status == "published"
    assert reloaded.get("e-0001").platform_post_id == "at://post/1"
    assert reloaded.get("e-0001").published_at == PUBLISHED_AT
    assert reloaded.get("e-0002").status == "failed"
    assert reloaded.get("e-0002").attempts == 3
    assert reloaded.time_adjustment == timedelta(seconds=5)


def test_absent_entry_is_unpublished(tmp_path):
    """Checks that an entry missing from the ledger counts as unpublished, with zero attempts.

    Expected: status "unpublished" and attempts 0 for an entry id not in the ledger.
    If it fails: LedgerFile.get() no longer falls back to a default LedgerEntry.
    """
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")

    state = ledger.get("e-9999")

    assert state.status == "unpublished"
    assert state.attempts == 0


def test_load_or_create_does_not_write_a_file(tmp_path):
    """Checks that creating an empty ledger in memory does not write a file.

    Expected: no publication-ledger.yaml exists afterwards. The file is written on the first
    outcome (save), so a dry run never creates it.
    If it fails: load_or_create() saves too early, which would change dry-run behaviour.
    """
    path = tmp_path / "publication-ledger.yaml"

    LedgerFile.load_or_create(path, "story-1")

    assert not path.exists()


def test_load_missing_file_is_reported(tmp_path):
    """Checks that LedgerFile.load() on a missing file raises a clear error.

    Expected: FileMissingError whose message says "publication ledger not found".
    If it fails: the existence check in load() was removed or its message changed.
    """
    with pytest.raises(FileMissingError, match="publication ledger not found"):
        LedgerFile.load(tmp_path / "publication-ledger.yaml", "story-1")


def test_story_mismatch_is_refused(tmp_path):
    """Checks that a ledger for one story cannot be used for another (BL-3).

    Expected: LedgerMismatchError naming the ledger's story ("other-story").
    If it fails: the story-id check in LedgerFile.load() is missing or compares the wrong values.
    """
    path = tmp_path / "publication-ledger.yaml"
    LedgerFile.load_or_create(path, "other-story").save()

    with pytest.raises(LedgerMismatchError, match="belongs to story 'other-story'"):
        LedgerFile.load(path, "story-1")


def test_reset_restores_first_run_state_and_keeps_entries(tmp_path):
    """Checks that reset() clears all outcomes and the time adjustment but keeps the entry ids.

    Expected: after reset and save, each known entry is unpublished with no post id, error or
    attempts, and time_adjustment is 0s.
    If it fails: LedgerFile.reset() is missing a field or the entries are dropped (BL-27).
    """
    path = tmp_path / "publication-ledger.yaml"
    ledger = LedgerFile.load_or_create(path, "story-1")
    ledger.mark_published("e-0001", "bluesky", "at://post/1", PUBLISHED_AT, attempts=2)
    ledger.mark_failed("e-0002", "rejected: too long", permanent=True, attempts=1)
    ledger.add_time_adjustment(timedelta(hours=3))

    ledger.reset()
    ledger.save()

    saved = load_yaml(path, Ledger)
    assert set(saved.entries) == {"e-0001", "e-0002"}
    for state in saved.entries.values():
        assert state.status == "unpublished"
        assert state.published_at is None
        assert state.platform_post_id is None
        assert state.attempts == 0
        assert state.last_error is None
        assert state.error_permanent is False
    assert saved.time_adjustment == timedelta(0)


def test_mark_failed_keeps_the_attempt_count_across_runs(tmp_path):
    """Checks that attempts add up over repeated failures, so the ledger shows total tries.

    Expected: 3 + 2 attempts give 5.
    If it fails: mark_failed() overwrites the attempt count instead of adding to it.
    """
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")

    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=3)
    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=2)

    assert ledger.get("e-0001").attempts == 5


def test_mark_published_clears_the_last_error(tmp_path):
    """Checks that a successful publish after a failure removes the old error.

    Expected: last_error is None and error_permanent is False, and attempts add up (1 + 1 = 2).
    If it fails: mark_published() keeps the error from the earlier failure.
    """
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")
    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=1)

    ledger.mark_published("e-0001", "bluesky", "at://post/1", PUBLISHED_AT, attempts=1)

    state = ledger.get("e-0001")
    assert state.last_error is None
    assert state.error_permanent is False
    assert state.attempts == 2


def test_clear_failure_sets_unpublished_and_keeps_attempts(tmp_path):
    """Checks the reset of one permanently failed entry (offered by publish_until_done.py).

    Expected: after clear_failure and save, the entry is unpublished with no error and
    error_permanent False; its attempt count (2) is kept; other entries are untouched.
    If it fails: clear_failure() leaves the entry blocked or drops its history.
    """
    path = tmp_path / "publication-ledger.yaml"
    ledger = LedgerFile.load_or_create(path, "story-1")
    ledger.mark_published("e-0001", "bluesky", "at://post/1", PUBLISHED_AT, attempts=1)
    ledger.mark_failed("e-0002", "auth: 401 invalid password", permanent=True, attempts=2)

    ledger.clear_failure("e-0002")
    ledger.save()

    saved = load_yaml(path, Ledger)
    state = saved.entries["e-0002"]
    assert state.status == "unpublished"
    assert state.last_error is None
    assert state.error_permanent is False
    assert state.attempts == 2
    assert saved.entries["e-0001"].status == "published"


def test_negative_time_adjustment_is_refused(tmp_path):
    """Checks that a negative lateness is rejected, since it would mean a clock problem.

    Expected: ValueError mentioning "cannot be negative".
    If it fails: add_time_adjustment() accepts negative values, which would move due times
    earlier and could cause a burst of posts.
    """
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")

    with pytest.raises(ValueError, match="cannot be negative"):
        ledger.add_time_adjustment(timedelta(seconds=-1))
