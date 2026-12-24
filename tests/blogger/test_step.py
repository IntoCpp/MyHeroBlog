"""The publish step (requirements GUI-24, GUI-25, design §17.3): one result per step, the same
stop rules as publish_until_done.py, the lock, and the JSON line for the Project Manager."""

import json
import logging
from datetime import datetime, timezone

import pytest

from microblogger.blogger import step as step_module
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.step import (
    BLOCKED,
    BUSY,
    DONE,
    ERROR,
    NEXT_ENTRY,
    NOTHING_DUE,
    run_step,
)
from microblogger.common.files import load_yaml
from microblogger.common.lock import LOCK_NAME, ProjectLock
from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.common.models import Chronicle

NOW = datetime(2026, 12, 10, 8, 5, tzinfo=timezone.utc)


@pytest.fixture
def live_project(project_dir):
    """The sample project, set for a real run (dry_run false), with no ledger yet."""
    path = project_dir / "project.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("dry_run: true", "dry_run: false"),
                    encoding="utf-8")
    (project_dir / "publication-ledger.yaml").unlink(missing_ok=True)
    return project_dir


def _ledger(project_dir) -> LedgerFile:
    chronicle = load_yaml(project_dir / "chronicle.yaml", Chronicle)
    return LedgerFile.load_or_create(project_dir / "publication-ledger.yaml", chronicle.story.id)


def _publishing_blogger(project_dir, ids=("e-0001",), fail=None):
    """A stand-in for mb-blog that marks entries published (or failed) and returns an exit code."""

    def blogger(argv):
        ledger = _ledger(project_dir)
        for entry_id in ids:
            ledger.mark_published(entry_id, "bluesky", f"at://{entry_id}", NOW, attempts=1)
        if fail is not None:
            ledger.mark_failed(fail[0], "rejected: too long", permanent=fail[1], attempts=1)
        ledger.save()
        return 1 if fail else 0

    return blogger


def _step(project_dir, blogger, **kwargs):
    return run_step(project_dir, blogger=blogger, generate=lambda *a: None, now=lambda: NOW,
                    **kwargs)


def test_a_publishing_step_reports_the_next_entry(live_project):
    """Checks the "next_entry" result: something was published and more is to come; the next
    entry, its due time and the missed count are reported, and the lock is gone afterwards.

    Expected: next_entry, e-0002, due 2026-12-10T20:00:00+00:00, 0 missed; no lock file.
    If it fails: run_step() reads the queue before the run, or forgets to release the lock.
    """
    result = _step(live_project, _publishing_blogger(live_project))
    assert result.result == NEXT_ENTRY and result.entry == "e-0002"
    assert result.due == "2026-12-10T20:00:00+00:00" and result.missed == 0
    assert not (live_project / LOCK_NAME).exists()


@pytest.mark.parametrize(
    "blogger_ids, fail, expected, stops",
    [
        ((), None, NOTHING_DUE, False),
        (("e-0001", "e-0002", "e-0003"), None, DONE, True),
        ((), ("e-0001", False), ERROR, False),
        ((), ("e-0001", True), BLOCKED, True),
    ],
)
def test_results_follow_the_stop_rules(live_project, blogger_ids, fail, expected, stops):
    """Checks the results table of design §17.3: nothing published; all published; a transient
    failure (the next step retries); a permanent failure (stop).

    If it fails: the app and the script would stop (or go on) for different causes.
    """
    result = _step(live_project, _publishing_blogger(live_project, blogger_ids, fail))
    assert result.result == expected
    assert result.stops is stops


def test_a_failing_run_without_a_failed_entry_is_blocked(live_project):
    """Checks that a run that exits 1 before posting (for example missing credentials) gives
    "blocked": the next run would fail the same way.

    If it fails: the app would retry a broken configuration every interval.
    """
    result = _step(live_project, lambda argv: 1)
    assert result.result == BLOCKED and "stopped before posting e-0001" in result.reason


def test_dry_run_and_invalid_project_are_blocked_without_a_run(project_dir):
    """Checks that a project in dry run (the sample default) or with an invalid project.yaml is
    blocked, and mb-blog is not called.

    If it fails: the step publishes in a dry run, or raises instead of reporting.
    """
    calls = []
    result = _step(project_dir, lambda argv: calls.append(argv) or 0)
    assert result.result == BLOCKED and "dry_run" in result.reason
    (project_dir / "project.yaml").write_text("story_mode: XX\n", encoding="utf-8")
    assert _step(project_dir, lambda argv: calls.append(argv) or 0).result == BLOCKED
    assert calls == []


def test_a_lock_held_by_a_live_process_gives_busy(live_project):
    """Checks GUI-25: when another live process holds the lock, the step runs nothing and
    reports "busy" with that process id; the other's lock stays.

    If it fails: two runs could publish at the same time, or the app would stop a project that
    is only busy.
    """
    ProjectLock(live_project, exists=lambda pid: True).acquire(4242)
    calls = []
    result = _step(live_project, lambda argv: calls.append(argv) or 0,
                   lock=ProjectLock(live_project, exists=lambda pid: True))
    assert result.result == BUSY and result.process == 4242 and not result.stops
    assert calls == [] and (live_project / LOCK_NAME).exists()


def test_a_stale_lock_is_taken_over_with_a_warning_in_the_log(live_project):
    """Checks that a lock left by a process that no longer exists is taken over and a WARNING
    line is written to blogger.log (so the Project Manager's badge counts it).

    If it fails: a crash would block the project until the operator deletes the file.
    """
    ProjectLock(live_project, exists=lambda pid: True).acquire(4242)
    result = _step(live_project, _publishing_blogger(live_project),
                   lock=ProjectLock(live_project, exists=lambda pid: False))
    assert result.result == NEXT_ENTRY
    log = (live_project / "blogger.log").read_text(encoding="utf-8")
    assert "WARNING a stale lock of process 4242 was taken over" in log


def test_the_step_closes_its_log_handlers(live_project):
    """Checks that no log file stays open after a step (Windows cannot rename an open file,
    GUI-30): a run attaches the log handlers, and the step removes them.

    If it fails: Rotate log would fail on Windows while publish_until_done.py waits.
    """
    from microblogger.common.logging_setup import setup_logging

    def blogger(argv):  # opens blogger.log as a real run does; posts nothing
        setup_logging(live_project, "blogger.log")
        return 0

    _step(live_project, blogger)
    assert logging.getLogger(LOGGER_NAME).handlers == []


def test_json_line_is_the_last_line_of_the_output(live_project, monkeypatch, capsys):
    """Checks the --json output for the Project Manager: one line of ASCII JSON, last on stdout,
    exit 0 unless blocked.

    If it fails: the app could not read the step's result.
    """
    monkeypatch.setattr(step_module, "load_dotenv_file", lambda *a, **k: False)
    monkeypatch.setattr(
        step_module, "run_step", lambda project_dir: step_module.StepResult(NOTHING_DUE)
    )
    assert step_module.main([str(live_project), "--json"]) == 0
    last = capsys.readouterr().out.strip().splitlines()[-1]
    assert json.loads(last)["result"] == NOTHING_DUE and last.isascii()
