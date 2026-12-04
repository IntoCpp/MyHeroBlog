import logging
from datetime import datetime, timedelta, timezone

from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.runner import EXIT_FAILED, EXIT_OK, run_dry, run_publish
from microblogger.common.files import load_yaml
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
    return run_publish(
        chronicle,
        ledger,
        origin=ORIGIN,
        platform="bluesky",
        publisher=publisher,
        now=now,
        sleep=sleeps.append,
    )


def test_nothing_due_exits_zero_and_publishes_nothing(project_dir, make_publisher, make_clock):
    publisher = make_publisher()
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN - timedelta(minutes=1)), sleeps)

    assert code == EXIT_OK
    assert publisher.published == []


def test_publishes_in_order_and_saves_after_each_entry(project_dir, make_publisher, make_clock):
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


def test_a_late_first_entry_does_not_make_the_next_one_due_in_the_same_run(
    project_dir, make_publisher, make_clock
):
    publisher = make_publisher()
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN + timedelta(hours=13)), sleeps)

    assert code == EXIT_OK
    assert len(publisher.published) == 1
    _, ledger = _load(project_dir)
    assert ledger.time_adjustment == timedelta(hours=13)


def test_published_entries_are_never_posted_again(project_dir, make_publisher, make_clock):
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
    publisher = make_publisher([PERMANENT])
    sleeps = []

    code = _run(project_dir, publisher, make_clock(ORIGIN), sleeps)

    assert code == EXIT_FAILED
    assert len(publisher.published) == 1
    assert sleeps == []
    _, ledger = _load(project_dir)
    assert ledger.get("e-0001").error_permanent is True
    assert ledger.get("e-0002").status == "unpublished"


def test_later_run_refuses_to_retry_a_permanent_failure(project_dir, make_publisher, make_clock):
    _, ledger = _load(project_dir)
    ledger.mark_failed("e-0001", "rejected: content too long", permanent=True, attempts=1)
    ledger.save()
    publisher = make_publisher()

    code = _run(project_dir, publisher, make_clock(ORIGIN), [])

    assert code == EXIT_FAILED
    assert publisher.published == []


def test_later_run_retries_a_transient_failure_first(project_dir, make_publisher, make_clock):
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
    chronicle, _ = _load(project_dir)
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        code = run_dry(chronicle, DryRunPublisher())

    assert code == EXIT_OK
    for entry in chronicle.entries:
        assert f"DRY RUN would publish {entry.entry_id}: {entry.text}" in caplog.text
    assert ledger_path.read_bytes() == before
