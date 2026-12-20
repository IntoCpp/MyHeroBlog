from datetime import datetime, timedelta, timezone

from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import due_time, effective_origin, held_back, next_entry
from microblogger.common.models import Chronicle, ChronicleEntry

ORIGIN = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)


def _chronicle(*offsets: str) -> Chronicle:
    return Chronicle.model_validate(
        {
            "schema_version": 2,
            "story": {"id": "story-1", "title": "T"},
            "characters": [{"id": "c", "name": "C"}],
            "generated_at": "2026-12-04T09:00:00+00:00",
            "entries": [
                {
                    "entry_id": f"e-{index + 1:04d}",
                    "character": "c",
                    "publish_after": offset,
                    "text": "x",
                }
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
    """Checks the basic due-time rule (BL-5): due time = origin + the entry's offset.

    Expected: an entry at 12h is due 12 hours after the origin.
    If it fails: due_time() computes the sum incorrectly, or the duration parsing is wrong.
    """
    entry = ChronicleEntry(entry_id="e-0002", character="c", publish_after="12h", text="x")

    assert due_time(ORIGIN, entry) == ORIGIN + timedelta(hours=12)


def test_effective_origin_adds_the_time_adjustment():
    """Checks that accumulated lateness moves the origin later (BL-30).

    Expected: origin + 90 s gives the effective origin.
    If it fails: effective_origin() ignores time_adjustment.
    """
    assert effective_origin(ORIGIN, timedelta(seconds=90)) == ORIGIN + timedelta(seconds=90)


def test_worked_example_from_design_6_3(tmp_path):
    """Reproduces the worked example in the design (section 6.3) for the catch-up rule.

    Origin 08:00, entries at 0s and 12h. The first post goes out 12 s late, so the second post
    is due at 20:00:12, not 20:00:00.
    If it fails: the lateness is not carried into the next due time, which would make the
    schedule drift from the design.
    """
    chronicle = _chronicle("0s", "12h")
    ledger = _ledger(tmp_path, {})

    first = next_entry(chronicle.entries, ledger)
    first_due = due_time(effective_origin(ORIGIN, ledger.time_adjustment), first)
    actual_publish = ORIGIN + timedelta(seconds=12)
    ledger.mark_published(first.entry_id, "bluesky", "post-1", actual_publish, attempts=1)
    ledger.add_time_adjustment(actual_publish - first_due)

    second = next_entry(chronicle.entries, ledger)
    second_due = due_time(effective_origin(ORIGIN, ledger.time_adjustment), second)

    assert ledger.time_adjustment == timedelta(seconds=12)
    assert second_due == datetime(2026, 12, 10, 20, 0, 12, tzinfo=timezone.utc)


def test_next_entry_is_the_first_unpublished_one_in_chronicle_order(tmp_path):
    """Checks that next_entry() returns the first entry not yet published, in chronicle order.

    Setup: e-0001 is published. Expected: e-0002 is returned.
    If it fails: next_entry() does not follow chronicle order.
    """
    chronicle = _chronicle("0s", "12h", "24h")
    ledger = _ledger(tmp_path, {"e-0001": "published"})

    assert next_entry(chronicle.entries, ledger).entry_id == "e-0002"


def test_next_entry_never_looks_past_an_unpublished_entry(tmp_path):
    """Checks that entries are never skipped (BL-12): after the last published entry, the first
    unpublished one is returned.

    Setup: e-0001 published; e-0002 and e-0003 not. Expected: e-0002.
    If it fails: next_entry() skips over unpublished entries. Posts would be left out.
    """
    chronicle = _chronicle("0s", "12h", "24h")
    ledger = _ledger(tmp_path, {"e-0001": "published"})

    assert next_entry(chronicle.entries, ledger).entry_id == "e-0002"


def test_entries_before_the_last_published_one_are_held_back(tmp_path):
    """Checks MC-29: an unpublished entry that comes before the last published one was added in
    the past (a new or regenerated character). It waits for a reset instead of being posted now.

    Setup: e-0002 is published, e-0001 is not. Expected: next is e-0003, and held_back() lists
    e-0001. After a reset (nothing published), e-0001 is next again.
    If it fails: next_entry() or held_back() (blogger/scheduler.py) would post an old entry in
    the middle of the story, or never post it.
    """
    chronicle = _chronicle("0s", "12h", "24h")
    ledger = _ledger(tmp_path, {"e-0002": "published"})

    assert next_entry(chronicle.entries, ledger).entry_id == "e-0003"
    assert [entry.entry_id for entry in held_back(chronicle.entries, ledger)] == ["e-0001"]
    ledger.reset()
    assert next_entry(chronicle.entries, ledger).entry_id == "e-0001"


def test_a_failed_entry_is_returned_so_it_can_be_retried(tmp_path):
    """Checks that a failed entry is still returned as the next one, so it is retried.

    Expected: e-0001 (status failed) is returned.
    If it fails: next_entry() treats failed as done and skips it.
    """
    chronicle = _chronicle("0s", "12h")
    ledger = _ledger(tmp_path, {"e-0001": "failed"})

    assert next_entry(chronicle.entries, ledger).entry_id == "e-0001"


def test_next_entry_is_none_when_everything_is_published(tmp_path):
    """Checks that next_entry() returns None once every entry is published (the run is done).

    Expected: None.
    If it fails: run_publish() would keep looking for entries after the story is finished.
    """
    chronicle = _chronicle("0s", "12h")
    ledger = _ledger(tmp_path, {"e-0001": "published", "e-0002": "published"})

    assert next_entry(chronicle.entries, ledger) is None
