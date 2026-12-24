"""One publish step: the body of publish_until_done.py's loop, used by the script (in-process) and
by the Project Manager (as a subprocess). Requirements GUI-24, GUI-25, CLI-10; design §17.3.

A step takes the project lock, runs the normal publish path (mb-blog PROJECT_DIR, with
auto-continue as configured; when nothing is left, auto-continue gets one more chance), and
reports what happened as a StepResult. It closes its log handlers when it ends, so no log file
stays open between two steps.

    python -m microblogger.blogger.step PROJECT_DIR [--json]

With --json the last line of standard output is the result as one line of ASCII JSON (the run's
console log lines come before it). Exit code: 1 for "blocked", else 0.
"""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from microblogger.blogger.cli import continue_story
from microblogger.blogger.cli import main as run_blogger
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import (
    due_time,
    effective_origin,
    missed_entries,
    next_entry,
)
from microblogger.blogger.selection import publishable
from microblogger.common.clock import utc_now
from microblogger.common.env import load_dotenv_file
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import ProjectPaths, load_yaml, resolve_project_paths
from microblogger.common.lock import LockBusy, ProjectLock
from microblogger.common.logging_setup import close_logging
from microblogger.common.models import Chronicle, ChronicleEntry, LedgerEntry, ProjectConfig
from microblogger.common.project import load_project

# Results (design §17.3). The app and the script stop for the same causes.
BUSY = "busy"  # the lock is held by a live process; nothing ran
BLOCKED = "blocked"  # dry run, a permanent failure, or a cause the next run repeats: stop
DONE = "done"  # nothing left to publish after auto-continue had its chance: stop
ERROR = "error"  # a transient failure; the next step retries it
NEXT_ENTRY = "next_entry"  # something was published; more to come
NOTHING_DUE = "nothing_due"  # nothing was published; more to come


@dataclass(frozen=True)
class StepResult:
    result: str
    exit_code: int = 0
    entry: str | None = None  # the next entry to publish
    due: str | None = None  # its due time, UTC, ISO 8601
    missed: int | None = None  # missed entries now (BL-32)
    reason: str | None = None  # one line, for "blocked", "error" and "busy"
    process: int | None = None  # the process that holds the lock ("busy")

    @property
    def stops(self) -> bool:
        """True when the caller stops running the project (blocked or done)."""
        return self.result in (BLOCKED, DONE)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=True)


@dataclass(frozen=True)
class _Queue:
    """The next entry and its ledger state; entry is None when everything is published."""

    config: ProjectConfig
    chronicle: Chronicle
    ledger: LedgerFile
    entries: list[ChronicleEntry]
    entry: ChronicleEntry | None
    state: LedgerEntry | None


def _queue(paths: ProjectPaths) -> _Queue:
    config = load_project(paths).enabled_only()
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    entries = publishable(chronicle, config)
    entry = next_entry(entries, ledger)
    state = ledger.get(entry.entry_id) if entry is not None else None
    return _Queue(config, chronicle, ledger, entries, entry, state)


def _queue_or_continue(paths: ProjectPaths, generate: Callable[..., None]) -> _Queue:
    """The queue; when it is empty and auto_continue is on, first generate the next part.
    mb-blog checks the queue only at the start of a run, so without this the step would report
    "done" before the next part is generated."""
    queue = _queue(paths)
    if queue.entry is None and queue.config.auto_continue:
        load_dotenv_file()  # the API key is needed to generate (mb-blog loads it too)
        generate(paths, queue.config)
        queue = _queue(paths)
    return queue


def is_blocked(state: LedgerEntry | None) -> bool:
    """True when the entry failed permanently: no run posts it until the ledger is reset."""
    return state is not None and state.status == "failed" and state.error_permanent


def _published_count(ledger: LedgerFile) -> int:
    return sum(1 for entry in ledger.ledger.entries.values() if entry.status == "published")


def _blocked_by_failure(queue: _Queue, exit_code: int) -> StepResult:
    assert queue.entry is not None and queue.state is not None
    return StepResult(
        BLOCKED,
        exit_code,
        entry=queue.entry.entry_id,
        reason=(
            f"entry {queue.entry.entry_id} failed permanently ({queue.state.last_error}); fix "
            f"the cause, then reset it in {queue.ledger.path}"
        ),
    )


def _schedule(queue: _Queue, now: datetime) -> tuple[str | None, int | None]:
    """The due time of the next entry and the count of missed entries, or (None, None)."""
    origin = queue.config.publishing.origin
    if queue.entry is None or origin is None:
        return None, None
    start = effective_origin(origin, queue.ledger.time_adjustment)
    missed = missed_entries(
        queue.entries, queue.ledger, start, now, queue.config.publishing.catch_up_after
    )
    return due_time(start, queue.entry).isoformat(), len(missed)


def run_step(
    project_dir: str | Path,
    blogger: Callable[[list[str]], int] = run_blogger,
    generate: Callable[..., None] = continue_story,
    now: Callable[[], datetime] = utc_now,
    lock: ProjectLock | None = None,
) -> StepResult:
    """One step on a project. Never raises for a project problem: it is reported as a result."""
    lock = lock or ProjectLock(project_dir)
    try:
        lock.acquire()
    except LockBusy as exc:
        return StepResult(BUSY, 0, reason=str(exc), process=exc.process)
    try:
        return _step(Path(project_dir), blogger, generate, now, lock)
    except MicroBloggerError as exc:
        return StepResult(BLOCKED, exc.exit_code, reason=str(exc).splitlines()[0])
    finally:
        lock.release()
        close_logging()


def _step(
    project_dir: Path,
    blogger: Callable[[list[str]], int],
    generate: Callable[..., None],
    now: Callable[[], datetime],
    lock: ProjectLock,
) -> StepResult:
    paths = resolve_project_paths(project_dir)
    config = load_project(paths)
    if config.publishing.dry_run:
        return StepResult(
            BLOCKED, 1, reason="project.yaml has publishing.dry_run: true; nothing is posted"
        )
    before = _queue_or_continue(paths, generate)
    if before.entry is None:
        return StepResult(DONE, 0, reason="every entry is published")
    if is_blocked(before.state):
        return _blocked_by_failure(before, 1)
    published_before = _published_count(before.ledger)

    code = blogger([str(project_dir)])
    if lock.took_over is not None:
        # Written to blogger.log by the run's own logger would need it open; the run has
        # ended, so the warning goes into the result and the script's output instead.
        stale = lock.took_over
        lock.took_over = None
        _warn_takeover(paths, stale.process)

    after = _queue_or_continue(paths, generate)
    if after.entry is None:
        return StepResult(DONE, code, reason="every entry is published")
    if is_blocked(after.state):
        return _blocked_by_failure(after, code)
    due, missed = _schedule(after, now())
    if code != 0 and (after.state is None or after.state.status != "failed"):
        return StepResult(
            BLOCKED,
            code,
            entry=after.entry.entry_id,
            due=due,
            missed=missed,
            reason=f"the run stopped before posting {after.entry.entry_id}; see blogger.log",
        )
    if code != 0:
        return StepResult(
            ERROR,
            code,
            entry=after.entry.entry_id,
            due=due,
            missed=missed,
            reason=f"{after.entry.entry_id} failed ({after.state.last_error}); the next step "
            "retries it",
        )
    published = _published_count(after.ledger) > published_before
    return StepResult(
        NEXT_ENTRY if published else NOTHING_DUE,
        0,
        entry=after.entry.entry_id,
        due=due,
        missed=missed,
    )


def _warn_takeover(paths: ProjectPaths, process: int) -> None:
    """A stale lock was taken over: one WARNING line in blogger.log, so the badge counts it."""
    stamp = utc_now().strftime("%Y-%m-%d %H:%M:%S")
    line = (
        f"{stamp},000 WARNING a stale lock of process {process} was taken over (that run "
        "ended without removing it)\n"
    )
    with open(paths.blogger_log, "a", encoding="utf-8") as log:
        log.write(line)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m microblogger.blogger.step",
        description="Run one publish step on a project (the step of publish_until_done.py).",
    )
    parser.add_argument("project_dir", help="project folder with project.yaml")
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the result as one line of JSON, the last line of the output",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv_file()
    result = run_step(args.project_dir)
    if args.json:
        sys.stdout.flush()
        print(result.to_json(), flush=True)
    else:
        print(f"{result.result}: {result.reason or result.entry or ''}".rstrip(": "))
    return 1 if result.result == BLOCKED else 0


if __name__ == "__main__":
    raise SystemExit(main())
