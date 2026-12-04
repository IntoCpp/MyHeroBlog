from datetime import datetime, timedelta, timezone

from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import due_time, effective_origin, next_entry
from microblogger.common.models import Chronicle, ChronicleEntry

ORIGIN = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)


def _chronicle(*offsets: str) -> Chronicle:
    return Chronicle.model_validate(
        {
            "schema_version": 1,
            "story": {"id": "story-1", "title": "T", "character_name": "C"},
            "generated_at": "2026-12-04T09:00:00+00:00",
            "entries": [
                {"entry_id": f"e-{index + 1:04d}", "publish_after": offset, "text": "x"}
                for index, offset in enumerate(offsets)
            ],
        }
    )


def _ledger(tmp_path, status_by_id: dict[str, str]) -> LedgerFile:
    ledger = LedgerFile.load_or_create(tmp_path / "publication-ledger.yaml", "story-1")
    for entry_id, status in status_by_id.items():
        if status == "published":
            ledger.mark_published(entry_id, "bluesky", "post", ORIGIN, attempts=1)
        elif status == "failed":
            ledger.mark_failed(entry_id, "network: timeout", permanent=False, attempts=1)
    return ledger


def test_due_time_adds_the_entry_offset_to_the_effective_origin():
    entry = ChronicleEntry(entry_id="e-0002", publish_after="12h", text="x")

    assert due_time(ORIGIN, entry) == ORIGIN + timedelta(hours=12)


def test_effective_origin_adds_the_time_adjustment():
    assert effective_origin(ORIGIN, timedelta(seconds=90)) == ORIGIN + timedelta(seconds=90)


def test_worked_example_from_design_6_3(tmp_path):
    """Origin 08:00, entries at 0s and 12h. The first post goes out 12 s late."""
    chronicle = _chronicle("0s", "12h")
    ledger = _ledger(tmp_path, {})

    first = next_entry(chronicle, ledger)
    first_due = due_time(effective_origin(ORIGIN, ledger.time_adjustment), first)
    actual_publish = ORIGIN + timedelta(seconds=12)
    ledger.mark_published(first.entry_id, "bluesky", "post-1", actual_publish, attempts=1)
    ledger.add_time_adjustment(actual_publish - first_due)

    second = next_entry(chronicle, ledger)
    second_due = due_time(effective_origin(ORIGIN, ledger.time_adjustment), second)

    assert ledger.time_adjustment == timedelta(seconds=12)
    assert second_due == datetime(2026, 12, 10, 20, 0, 12, tzinfo=timezone.utc)


def test_next_entry_is_the_first_unpublished_one_in_chronicle_order(tmp_path):
    chronicle = _chronicle("0s", "12h", "24h")
    ledger = _ledger(tmp_path, {"e-0001": "published"})

    assert next_entry(chronicle, ledger).entry_id == "e-0002"


def test_next_entry_never_looks_past_an_unpublished_entry(tmp_path):
    chronicle = _chronicle("0s", "12h", "24h")
    ledger = _ledger(tmp_path, {"e-0002": "published"})

    assert next_entry(chronicle, ledger).entry_id == "e-0001"


def test_a_failed_entry_is_returned_so_it_can_be_retried(tmp_path):
    chronicle = _chronicle("0s", "12h")
    ledger = _ledger(tmp_path, {"e-0001": "failed"})

    assert next_entry(chronicle, ledger).entry_id == "e-0001"


def test_next_entry_is_none_when_everything_is_published(tmp_path):
    chronicle = _chronicle("0s", "12h")
    ledger = _ledger(tmp_path, {"e-0001": "published", "e-0002": "published"})

    assert next_entry(chronicle, ledger) is None
