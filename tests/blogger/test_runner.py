import logging
from datetime import datetime, timedelta, timezone

from microblogger.blogger.accounts import single_publisher_accounts
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.runner import EXIT_FAILED, EXIT_OK, run_dry, run_publish, run_shift
from microblogger.common.files import load_yaml, resolve_project_paths
from microblogger.common.project import load_project
from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.common.models import Chronicle, Ledger
from microblogger.publishing.base import PublishResult
from microblogger.publishing.dry_run import DryRunPublisher

ORIGIN = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
TRANSIENT = PublishResult(ok=False, error_code="network", error_message="timeout")
PERMANENT = PublishResult(ok=False, error_code="rejected", error_message="content too long", permanent=True)


def _load(project_dir):
    chronicle = load_yaml(project_dir / "chronicle.yaml", Chronicle)
    ledger = LedgerFile.load_or_create(project_dir / "publication-ledger.yaml", chronicle.story.id)
    return chronicle, ledger


def _run(project_dir, publisher, now, sleeps):
    chronicle, ledger = _load(project_dir)
    config = load_project(resolve_project_paths(project_dir))
    return run_publish(
        chronicle,
        ledger,
        origin=ORIGIN,
        config=config,
        accounts=single_publisher_accounts(config, {}, publisher),
        now=now,
        sleep=sleeps.append,
    )


def test_nothing_due_exits_zero_and_publishes_nothing(project_dir, make_publisher, make_clock):
    """Checks that a run before the first due time exits cleanly without posting.

    Setup: the clock is one minute before the origin. Expected: EXIT_OK and no post.
    If it fails: run_publish() compares due time with the clock in the wrong direction.
    """
    publisher = make_publisher()
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN - timedelta(minutes=1)), sleeps)

    assert code == EXIT_OK
    assert publisher.published == []


def test_publishes_in_order_and_saves_after_each_entry(project_dir, make_publisher, make_clock):
    """Checks that entries go out in chronicle order over three runs, one run per due time.

    Expected: after each run the ledger on disk already shows the entry as published (so a crash
    loses at most the post in flight, BL-16), and all three texts are posted in order.
    If it fails: the ledger is not saved after each entry, or entries are posted out of order.
    """
    publisher = make_publisher()
    sleeps = []
    chronicle, _ = _load(project_dir)

    for hours in (0, 12, 24):
        assert _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=hours)), sleeps) == EXIT_OK
        saved = load_yaml(project_dir / "publication-ledger.yaml", Ledger)
        assert f"e-{hours // 12 + 1:04d}" in saved.entries

    assert publisher.published == [entry.text for entry in chronicle.entries]

    assert _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=30)), sleeps) == EXIT_OK
    assert len(publisher.published) == 3


def test_a_late_entry_does_not_move_the_schedule(project_dir, make_publisher, make_clock):
    """Checks BL-30 (revision 5): a publish 5 minutes late (not missed) leaves the time
    adjustment at 0s, so the next entry stays due at its own time.

    Expected: e-0001 posted at 08:05; time_adjustment 0s; e-0002 posted by a run at exactly
    20:00 (origin + 12h).
    If it fails: run_publish() still adds lateness to the time adjustment (the drift the operator
    asked to remove).
    """
    publisher = make_publisher()
    assert _run(project_dir, publisher, make_clock(ORIGIN + timedelta(minutes=5)), []) == EXIT_OK
    _, ledger = _load(project_dir)
    assert ledger.time_adjustment == timedelta(0)
    assert _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=12)), []) == EXIT_OK
    assert len(publisher.published) == 2


def test_missed_entries_are_caught_up_one_per_spacing(project_dir, make_publisher, make_clock):
    """Checks BL-32: entries due longer ago than catch_up_after (30m) are published in order, one
    per catch_up_spacing (10m) counted from the last publish, one per run.

    Setup: the first run is 25h after the origin, so the three entries (0h, 12h, 24h) are missed.
    Expected: run 1 posts e-0001 (no earlier publish); a run 5 minutes later posts nothing and
    logs "catching up"; runs at +10m and +20m post e-0002 and e-0003. time_adjustment stays 0s.
    If it fails: run_publish() publishes a burst after a pause, or waits too long between
    missed entries.
    """
    publisher = make_publisher()
    start = ORIGIN + timedelta(hours=25)
    assert _run(project_dir, publisher, make_clock(start), []) == EXIT_OK
    assert len(publisher.published) == 1
    assert _run(project_dir, publisher, make_clock(start + timedelta(minutes=5)), []) == EXIT_OK
    assert len(publisher.published) == 1
    for minutes in (10, 20):
        _run(project_dir, publisher, make_clock(start + timedelta(minutes=minutes)), [])
    assert len(publisher.published) == 3
    _, ledger = _load(project_dir)
    assert ledger.time_adjustment == timedelta(0)


def test_a_run_stops_after_a_missed_entry(project_dir, make_publisher, make_clock, caplog):
    """Checks BL-32 (operator, 2026-12-22): after a run publishes a missed entry it stops, even
    when the next entry is due; the next run publishes that entry without waiting for the
    spacing, because it is not missed.

    Setup: clock at 12h05m: e-0001 (0h) is missed, e-0002 (12h) is due 5 minutes ago.
    Expected: run 1 posts e-0001 only and logs the catch-up; a run 1 minute later posts e-0002.
    If it fails: run_publish() goes on after a missed entry, or spaces entries that are not
    missed.
    """
    publisher = make_publisher()
    start = ORIGIN + timedelta(hours=12, minutes=5)
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        assert _run(project_dir, publisher, make_clock(start), []) == EXIT_OK
    assert len(publisher.published) == 1
    assert "catching up: e-0001 was missed" in caplog.text
    _run(project_dir, publisher, make_clock(start + timedelta(minutes=1)), [])
    assert len(publisher.published) == 2


def test_shift_missed_moves_the_rest_of_the_story_once(project_dir, make_publisher, make_clock):
    """Checks BL-33: --shift-missed adds the lateness of the first missed entry to the time
    adjustment and publishes nothing; the next run posts that entry, and the later ones keep
    their spacing. With no missed entry, nothing changes.

    Setup: 25h after the origin, every entry is missed.
    Expected: time_adjustment 25h; a run at the same time posts e-0001 only; e-0002 is due 12h
    later. A second --shift-missed changes nothing.
    If it fails: run_shift() shifts by the wrong amount, or publishes.
    """
    publisher = make_publisher()
    now = make_clock(ORIGIN + timedelta(hours=25))
    chronicle, ledger = _load(project_dir)
    config = load_project(resolve_project_paths(project_dir))
    assert run_shift(chronicle, ledger, ORIGIN, config, now=now) == EXIT_OK
    _, ledger = _load(project_dir)
    assert ledger.time_adjustment == timedelta(hours=25)
    assert publisher.published == []

    _run(project_dir, publisher, now, [])
    _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=36, minutes=59)), [])
    assert len(publisher.published) == 1
    chronicle, ledger = _load(project_dir)
    assert run_shift(chronicle, ledger, ORIGIN, config, now=now) == EXIT_OK
    assert ledger.time_adjustment == timedelta(hours=25)


def test_published_entries_are_never_posted_again(project_dir, make_publisher, make_clock):
    """Checks that an entry already marked published in the ledger is skipped (no duplicate post).

    Setup: e-0001 is recorded as published. Expected: only e-0002 is posted.
    If it fails: next_entry() or run_publish() ignores the ledger status.
    """
    chronicle, ledger = _load(project_dir)
    ledger.mark_published("e-0001", "bluesky", "at://post/1", ORIGIN, attempts=1)
    ledger.save()
    publisher = make_publisher()

    code = _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=24)), [])

    assert code == EXIT_OK
    assert publisher.published == [chronicle.entries[1].text]


def test_transient_failure_is_retried_with_waits_of_5_and_15_seconds(
    project_dir, make_publisher, make_clock
):
    """Checks the retry policy for temporary failures (BL-14, design 6.4).

    Setup: the first two attempts fail with a network error, the third succeeds.
    Expected: three attempts, sleeps of 5 s then 15 s, the entry is published with attempts=3.
    If it fails: RETRY_DELAYS_SECONDS or publish_with_retry() changed.
    """
    publisher = make_publisher([TRANSIENT, TRANSIENT, PublishResult(ok=True, post_id="at://1")])
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN), sleeps)

    assert code == EXIT_OK
    assert len(publisher.published) == 3
    assert sleeps == [5, 15]
    _, ledger = _load(project_dir)
    assert ledger.get("e-0001").status == "published"
    assert ledger.get("e-0001").attempts == 3


def test_transient_failure_after_three_attempts_stops_the_run(project_dir, make_publisher, make_clock):
    """Checks that a temporary failure which persists through all attempts stops the run.

    Setup: three network failures in a row. Expected: exit EXIT_FAILED after exactly three
    attempts, the entry is "failed" with error_permanent False, and last_error is "network: timeout".
    If it fails: the attempt limit (MAX_ATTEMPTS) or the failed-state recording changed.
    """
    publisher = make_publisher([TRANSIENT, TRANSIENT, TRANSIENT])
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN), sleeps)

    assert code == EXIT_FAILED
    assert len(publisher.published) == 3
    assert sleeps == [5, 15]
    _, ledger = _load(project_dir)
    state = ledger.get("e-0001")
    assert state.status == "failed"
    assert state.error_permanent is False
    assert state.last_error == "network: timeout"


def test_permanent_failure_is_not_retried_and_stops_the_run(project_dir, make_publisher, make_clock):
    """Checks that a permanent failure (for example rejected content) is not retried.

    Expected: exactly one attempt, no sleep, EXIT_FAILED, the entry is recorded as failed with
    error_permanent True, and the next entry is left unpublished.
    If it fails: publish_with_retry() ignores result.permanent, or the run continues past a failure.
    """
    publisher = make_publisher([PERMANENT])
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN), sleeps)

    assert code == EXIT_FAILED
    assert len(publisher.published) == 1
    assert sleeps == []
    _, ledger = _load(project_dir)
    assert ledger.get("e-0001").error_permanent is True
    assert ledger.get("e-0002").status == "unpublished"


def test_later_run_refuses_to_retry_a_permanent_failure(
    project_dir, make_publisher, make_clock, caplog
):
    """Checks that a permanent failure saved by an earlier run blocks the next run.

    Setup: the ledger records e-0001 as permanently failed. Expected: EXIT_FAILED, nothing
    posted, and the log names the ledger file and says the error must be reset.
    If it fails: run_publish() no longer checks error_permanent at the start of a run, or the
    message no longer tells the operator which file to reset.
    """
    _, ledger = _load(project_dir)
    ledger.mark_failed("e-0001", "rejected: content too long", permanent=True, attempts=1)
    ledger.save()
    publisher = make_publisher()

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        code = _run(project_dir, publisher, make_clock(ORIGIN), [])

    assert code == EXIT_FAILED
    assert publisher.published == []
    assert f"ledger {ledger.path} and must be reset" in caplog.text


def test_a_new_permanent_failure_names_the_ledger_to_reset(
    project_dir, make_publisher, make_clock, caplog
):
    """Checks that the run that records a permanent failure says where to reset it.

    Expected: the log names the ledger file and says the error must be reset.
    If it fails: run_publish() lost the follow-up message after mark_failed().
    """
    publisher = make_publisher([PERMANENT])

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        _run(project_dir, publisher, make_clock(ORIGIN), [])

    _, ledger = _load(project_dir)
    assert f"ledger {ledger.path} and must be reset" in caplog.text


def test_later_run_retries_a_transient_failure_first(project_dir, make_publisher, make_clock):
    """Checks that a temporary failure from an earlier run is retried in the next run.

    Setup: the ledger records e-0001 as failed but not permanent. Expected: EXIT_OK, e-0001 is
    published, and its attempt count grows from 1 to 2.
    If it fails: next_entry() skips failed entries, or the attempt count is not kept.
    """
    _, ledger = _load(project_dir)
    ledger.mark_failed("e-0001", "network: timeout", permanent=False, attempts=1)
    ledger.save()
    publisher = make_publisher()

    code = _run(project_dir, publisher, make_clock(ORIGIN), [])

    assert code == EXIT_OK
    _, ledger = _load(project_dir)
    assert ledger.get("e-0001").status == "published"
    assert ledger.get("e-0001").attempts == 2


def test_dry_run_lists_every_entry_and_writes_nothing(project_dir, caplog):
    """Checks that run_dry() logs every entry's text in order and writes nothing.

    Expected: exit EXIT_OK, a "DRY RUN would publish <id>: della post: <text>" line per entry
    (character, kind, text: MC-31), and the
    ledger file is unchanged.
    If it fails: run_dry() changed its output format, skipped entries, or wrote a file.
    """
    chronicle, _ = _load(project_dir)
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    config = load_project(resolve_project_paths(project_dir))
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        code = run_dry(chronicle, config, {}, DryRunPublisher())

    assert code == EXIT_OK
    for entry in chronicle.entries:
        assert f"DRY RUN would publish {entry.entry_id}: della post: {entry.text}" in caplog.text
    assert ledger_path.read_bytes() == before


def test_a_permanent_failure_reset_to_unpublished_by_hand_is_retried(
    project_dir, make_publisher, make_clock
):
    """Checks the operator's recovery path: after a permanent failure is fixed, setting the
    status back to unpublished by hand lets the entry post again.

    Setup: e-0001 is permanently failed, and its status is set to unpublished while
    error_permanent stays True. Expected: the entry is posted.
    If it fails: the status check in run_publish() is too strict. This is the case the log
    message "set its status to unpublished" describes.
    """
    _, ledger = _load(project_dir)
    ledger.mark_failed("e-0001", "rejected: content too long", permanent=True, attempts=1)
    ledger.ledger.entries["e-0001"].status = "unpublished"
    ledger.save()
    publisher = make_publisher()

    code = _run(project_dir, publisher, make_clock(ORIGIN), [])

    assert code == EXIT_OK
    assert len(publisher.published) == 1


def test_existing_time_adjustment_is_kept_as_a_fixed_shift(project_dir, make_publisher, make_clock):
    """Checks BL-30 (revision 5): a ledger that already has a time adjustment keeps it, and it
    no longer grows.

    Setup: time_adjustment 3h in the ledger; the run is at 08:00 + 3h + 5m.
    Expected: e-0001 is posted; time_adjustment is still 3h.
    If it fails: the shift of an existing ledger (such as a long-running story) is lost or grows.
    """
    _, ledger = _load(project_dir)
    ledger.add_time_adjustment(timedelta(hours=3))
    ledger.save()
    publisher = make_publisher()
    _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=3, minutes=5)), [])
    _, ledger = _load(project_dir)
    assert len(publisher.published) == 1
    assert ledger.time_adjustment == timedelta(hours=3)

