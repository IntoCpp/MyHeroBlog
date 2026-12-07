"""Publish a project's chronicle until every entry is posted (real-life test).

Runs mb-blog again and again. Between runs it waits, so an entry is posted when its due time
comes. It stops when every entry is published, or when it cannot make progress: a permanent
failure that needs the operator, or a problem that the next run would repeat (for example
missing credentials). Every run uses the normal publish path, so the ledger and the retry rules
apply as usual.

Usage (from the project folder that contains pyproject.toml):
    uv run python scripts/publish_until_done.py PROJECT_DIR [--interval SECONDS]
"""

import argparse
import time
from collections.abc import Sequence
from pathlib import Path

from microblogger.blogger.cli import main as run_blogger
from microblogger.blogger.config import load_project_config
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import next_entry
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import load_yaml, resolve_project_paths
from microblogger.common.models import Chronicle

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
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    entry = next_entry(chronicle, ledger)
    if entry is None:
        return None, None
    return entry, ledger.get(entry.entry_id)


def _check_real_run(project_dir: Path) -> None:
    config = load_project_config(resolve_project_paths(project_dir))
    if config.publishing.dry_run:
        raise MicroBloggerError(
            "project.yaml has publishing.dry_run: true, so this would not post anything. "
            "Set it to false for a real-life test."
        )


def publish_until_done(project_dir: Path, interval: int, sleep=time.sleep) -> int:
    _check_real_run(project_dir)
    while True:
        entry, state = _ledger_state(project_dir)
        if entry is None:
            print("All entries are published. Done.")
            return EXIT_OK
        if state.status == "failed" and state.error_permanent:
            print(
                f"Entry {entry.entry_id} failed permanently ({state.last_error}). "
                "Fix the cause, then set its status to unpublished in publication-ledger.yaml."
            )
            return EXIT_STOPPED

        code = run_blogger([str(project_dir)])
        entry, state = _ledger_state(project_dir)
        if entry is None:
            print("All entries are published. Done.")
            return EXIT_OK
        if code != 0 and state.status != "failed":
            print(
                f"The run stopped before posting {entry.entry_id}. See blogger.log for the reason."
            )
            return code

        print(f"Next entry {entry.entry_id}. Waiting {interval} seconds before the next run.")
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
