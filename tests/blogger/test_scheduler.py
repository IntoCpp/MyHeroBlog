from datetime import datetime, timedelta, timezone

from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import (
    catch_up_end,
    catch_up_wait,
    due_time,
    effective_origin,
    held_back,
    is_missed,
    last_published_at,
    missed_entries,
    next_entry,
)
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
    """Checks that the ledger's fixed shift moves the origin later (BL-30).

    Expected: origin + 90 s gives the effective origin.
    If it fails: effective_origin() ignores time_adjustment.
    """
    assert effective_origin(ORIGIN, timedelta(seconds=90)) == ORIGIN + timedelta(seconds=90)


def test_missed_means_due_longer_ago_than_catch_up_after():
    """Checks the definition of a missed entry (BL-32): due more than catch_up_after ago.

    Expected: 31 minutes late is missed with catch_up_after 30m; exactly 30 minutes is not.
    If it fails: is_missed() compares in the wrong direction or includes the limit.
    """
    limit = timedelta(minutes=30)
    assert is_missed(ORIGIN, ORIGIN + timedelta(minutes=31), limit)
    assert not is_missed(ORIGIN, ORIGIN + timedelta(minutes=30), limit)


def test_catch_up_waits_for_the_spacing_after_the_last_publish(tmp_path):
    """Checks the spacing of the catch-up (BL-32): a missed entry may go out when
    catch_up_spacing has passed since the latest publish, or at once before the first publish.

    Expected: no wait without a publish; wait until 08:10 after a publish at 08:00 with 10m;
    no wait at 08:10.
    If it fails: catch_up_wait() or last_published_at() reads the ledger wrongly.
    """
    ledger = _ledger(tmp_path, {})
    spacing = timedelta(minutes=10)
    assert catch_up_wait(ORIGIN, last_published_at(ledger), spacing) is None
    ledger.mark_published("e-0001", "bluesky", "post", ORIGIN, attempts=1)
    ready = ORIGIN + spacing
    assert catch_up_wait(ORIGIN + timedelta(minutes=5), last_published_at(ledger), spacing) == ready
    assert catch_up_wait(ready, last_published_at(ledger), spacing) is None


def test_worked_example_from_design_18_2(tmp_path):
    """Reproduces the example of design §18.2: origin 08:00, entries every 2 h, the app closed
    from 09:00 to 15:00.

    Expected: at 15:00 the entries due at 10:00, 12:00 and 14:00 are missed (not the one at
    16:00); with a 10-minute check interval and spacing, the catch-up ends at 15:20; with a
    7-minute interval the step is 14 minutes, so it ends at 15:28.
    If it fails: missed_entries() or catch_up_end() no longer follows the design.
    """
    chronicle = _chronicle("0s", "2h", "4h", "6h", "8h")
    ledger = _ledger(tmp_path, {"e-0001": "published"})
    now = ORIGIN + timedelta(hours=7)
    missed = missed_entries(chronicle.entries, ledger, ORIGIN, now, timedelta(minutes=30))
    assert [e.entry_id for e in missed] == ["e-0002", "e-0003", "e-0004"]
    ten = timedelta(minutes=10)
    assert catch_up_end(now, len(missed), ten, ten) == now + timedelta(minutes=20)
    assert catch_up_end(now, len(missed), ten, timedelta(minutes=7)) == now + timedelta(minutes=28)
    assert catch_up_end(now, 0, ten, ten) is None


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
