from datetime import datetime, timedelta, timezone

import pytest

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.errors import FileMissingError, LedgerMismatchError
from microblogger.common.files import load_yaml
from microblogger.common.models import Ledger

PUBLISHED_AT = datetime(2026, 12, 10, 8, 0, 5, tzinfo=timezone.utc)


def test_round_trip_keeps_outcomes_and_time_adjustment(tmp_path):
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
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")

    state = ledger.get("e-9999")

    assert state.status == "unpublished"
    assert state.attempts == 0


def test_load_or_create_does_not_write_a_file(tmp_path):
    path = tmp_path / "publication-ledger.yaml"

    LedgerFile.load_or_create(path, "story-1")

    assert not path.exists()


def test_load_missing_file_is_reported(tmp_path):
    with pytest.raises(FileMissingError, match="publication ledger not found"):
        LedgerFile.load(tmp_path / "publication-ledger.yaml", "story-1")


def test_story_mismatch_is_refused(tmp_path):
    path = tmp_path / "publication-ledger.yaml"
    LedgerFile.load_or_create(path, "other-story").save()

    with pytest.raises(LedgerMismatchError, match="belongs to story 'other-story'"):
        LedgerFile.load(path, "story-1")


def test_reset_restores_first_run_state_and_keeps_entries(tmp_path):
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
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")

    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=3)
    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=2)

    assert ledger.get("e-0001").attempts == 5


def test_mark_published_clears_the_last_error(tmp_path):
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")
    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=1)

    ledger.mark_published("e-0001", "bluesky", "at://post/1", PUBLISHED_AT, attempts=1)

    state = ledger.get("e-0001")
    assert state.last_error is None
    assert state.error_permanent is False
    assert state.attempts == 2


def test_negative_time_adjustment_is_refused(tmp_path):
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")

    with pytest.raises(ValueError, match="cannot be negative"):
        ledger.add_time_adjustment(timedelta(seconds=-1))
