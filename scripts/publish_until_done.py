"""Publish a project's chronicle until every entry is posted (real-life test).

Runs mb-blog again and again. Between runs it waits, so an entry is posted when its due time
comes. It stops when every entry is published, or when it cannot make progress: a permanent
failure that needs the operator, or a problem that the next run would repeat (for example
missing credentials). Every run uses the normal publish path, so the ledger and the retry rules
apply as usual.

At start, if the next entry has a permanent failure from an earlier run, it asks the operator
to stop (and reset the ledger by hand) or to reset that entry now and continue.

Usage (from the project folder that contains pyproject.toml):
    uv run python scripts/publish_until_done.py PROJECT_DIR [--interval SECONDS]
"""

import argparse
import time
from collections.abc import Sequence
from pathlib import Path

from microblogger.blogger.cli import continue_story
from microblogger.blogger.cli import main as run_blogger
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import next_entry
from microblogger.blogger.selection import publishable
from microblogger.common.env import load_dotenv_file
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import load_yaml, resolve_project_paths
from microblogger.common.models import Chronicle
from microblogger.common.project import load_project

DEFAULT_INTERVAL_SECONDS = 60
EXIT_OK = 0
EXIT_STOPPED = 1
EXIT_BAD_ARGUMENTS = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run mb-blog repeatedly until every entry of the chronicle is published."
    )
    parser.add_argument("project_dir", type=Path, help="project folder with project.yaml")
    parser.add_argument(
        "--interval",
        type=int,
        default=DEFAULT_INTERVAL_SECONDS,
        help=f"seconds to wait between runs (default {DEFAULT_INTERVAL_SECONDS})",
    )
    return parser


def _ledger_state(project_dir: Path):
    """Return the next entry to publish (None when all are published) and its ledger state."""
    paths = resolve_project_paths(project_dir)
    config = load_project(paths)
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    entry = next_entry(publishable(chronicle, config), ledger)
    if entry is None:
        return None, None
    return entry, ledger.get(entry.entry_id)


def _next_entry_or_continue(project_dir: Path):
    """Like _ledger_state, but when nothing is left to publish, first run the next part of the
    story if project.yaml has auto_continue on. mb-blog checks the queue only at the start of a
    run, so without this check the script would stop before the next part is generated.
    """
    entry, state = _ledger_state(project_dir)
    if entry is None:
        load_dotenv_file()  # the API key is needed if a part is generated (mb-blog loads it too)
        paths = resolve_project_paths(project_dir)
        config = load_project(paths)
        if config.auto_continue:
            print("No entries left to publish. Checking whether the next part is needed.")
            continue_story(paths, config)
            entry, state = _ledger_state(project_dir)
    return entry, state


def _check_real_run(project_dir: Path) -> None:
    config = load_project(resolve_project_paths(project_dir))
    if config.publishing.dry_run:
        raise MicroBloggerError(
            "project.yaml has publishing.dry_run: true, so this would not post anything. "
            "Set it to false for a real-life test."
        )


def _is_blocked(state) -> bool:
    """True when the entry failed permanently: no run posts it until the ledger is reset."""
    return state.status == "failed" and state.error_permanent


def _print_blocked(project_dir: Path, entry, state) -> None:
    ledger_path = resolve_project_paths(project_dir).ledger
    print(
        f"Entry {entry.entry_id} failed permanently ({state.last_error}).\n"
        f"The error is in the ledger {ledger_path} and must be reset."
    )


def _ask_stop_or_reset(ask=input) -> str:
    """Ask the operator once; return "S" or "R". No answer (end of input) counts as stop."""
    while True:
        try:
            answer = ask(
                "A previous error was detected. Do you want to: [S]top the operation "
                "(please do a manual reset) or [R]eset the file now (by this script) and "
                "continue? [S/R] "
            )
        except EOFError:
            return "S"
        answer = answer.strip().upper()
        if answer in ("S", "R"):
            return answer
        print("Please type S or R.")


def _reset_entry(project_dir: Path, entry_id: str) -> None:
    paths = resolve_project_paths(project_dir)
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load(paths.ledger, chronicle.story.id)
    ledger.clear_failure(entry_id)
    ledger.save()
    print(f"Entry {entry_id} is reset to unpublished in {paths.ledger}. Continuing.")


def _check_previous_error(project_dir: Path, ask=input) -> bool:
    """Start-up check. Returns True when the run may go on, False when the operator stops it."""
    entry, state = _ledger_state(project_dir)
    if entry is None or not _is_blocked(state):
        return True
    _print_blocked(project_dir, entry, state)
    if _ask_stop_or_reset(ask) == "S":
        print(
            f"Stopped. Fix the cause, then set the status of {entry.entry_id} to unpublished "
            "in the ledger, or run this script again and answer R."
        )
        return False
    _reset_entry(project_dir, entry.entry_id)
    return True


def publish_until_done(project_dir: Path, interval: int, sleep=time.sleep, ask=input) -> int:
    _check_real_run(project_dir)
    if not _check_previous_error(project_dir, ask):
        return EXIT_STOPPED
    while True:
        entry, state = _next_entry_or_continue(project_dir)
        if entry is None:
            print("All entries are published. Done.")
            return EXIT_OK

        code = run_blogger([str(project_dir)])
        entry, state = _next_entry_or_continue(project_dir)
        if entry is None:
            print("All entries are published. Done.")
            return EXIT_OK
        if _is_blocked(state):
            # The cause (content, credentials, configuration) needs the operator: waiting for
            # the next run would change nothing.
            _print_blocked(project_dir, entry, state)
            print("Fix the cause, then run this script again; it will offer to reset the entry.")
            return EXIT_STOPPED
        if code != 0 and state.status != "failed":
            print(
                f"The run stopped before posting {entry.entry_id}. See blogger.log for the reason."
            )
            return code

        # No print here: mb-blog already logs one line per run (short log, MC-32).
        sleep(interval)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.interval < 1:
        print("error: --interval must be at least 1 second")
        return EXIT_BAD_ARGUMENTS
    try:
        return publish_until_done(args.project_dir, args.interval)
    except MicroBloggerError as exc:
        print(f"error: {exc}")
        return exc.exit_code
    except KeyboardInterrupt:
        print("Stopped by the operator. Run again to continue; published entries are kept.")
        return EXIT_STOPPED


if __name__ == "__main__":
    raise SystemExit(main())
