"""Command-line entry point for the Blogger (mb-blog). Design §6.1.

Usage:
  mb-blog PROJECT_DIR [-v]                      publish due entries (or a dry run, if
                                                project.yaml says so)
  mb-blog PROJECT_DIR [-v] --dry-run            list the posts in order, publish nothing
  mb-blog PROJECT_DIR [-v] --reset-ledger --yes restore the ledger to a first-run state
  mb-blog PROJECT_DIR [-v] --testconn           log in, read the profile, post nothing

Exit codes: 0 success or nothing due; 1 a stated error or a failed entry; 2 bad arguments.
"""

import argparse
import logging
import os
import sys
from collections.abc import Sequence

from microblogger.blogger.config import load_project_config, require_credentials, require_origin
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.runner import run_dry, run_publish
from microblogger.common.env import load_dotenv_file, secret_values
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import ProjectPaths, load_yaml, resolve_project_paths
from microblogger.common.logging_setup import LOGGER_NAME, log_run_start, setup_logging
from microblogger.common.models import Chronicle, ProjectConfig
from microblogger.publishing.base import Publisher
from microblogger.publishing.dry_run import DryRunPublisher
from microblogger.publishing.factory import make_publisher


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mb-blog",
        description=(
            "Publish the due entries of a story chronicle. Without options, publishes the "
            "entries that are due now and records the result in publication-ledger.yaml."
        ),
    )
    parser.add_argument(
        "project_dir", help="project folder that contains project.yaml and chronicle.yaml"
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="also show debug details in the console and in blogger.log",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--dry-run",
        action="store_true",
        help="list every post in order without waiting; publish nothing and write nothing",
    )
    modes.add_argument(
        "--testconn",
        action="store_true",
        help="check the account: log in and read the profile; post nothing",
    )
    modes.add_argument(
        "--reset-ledger",
        action="store_true",
        help="set every ledger entry to unpublished and the time adjustment to 0s (needs --yes)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm the reset; required with --reset-ledger",
    )
    return parser


def main(argv: Sequence[str] | None = None, publisher: Publisher | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.reset_ledger and not args.yes:
        parser.error("--reset-ledger requires --yes")
    if args.yes and not args.reset_ledger:
        parser.error("--yes is only valid with --reset-ledger")

    load_dotenv_file()

    try:
        paths = resolve_project_paths(args.project_dir)
    except MicroBloggerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code

    setup_logging(paths.root, "blogger.log", verbose=args.verbose, secrets=secret_values())
    log_run_start("mb-blog", _mode_name(args), paths.root)
    logger = logging.getLogger(LOGGER_NAME)
    try:
        if args.reset_ledger:
            return _reset(paths)
        if args.testconn:
            return _testconn(paths, publisher)
        return _publish(paths, dry_run=args.dry_run, publisher=publisher)
    except MicroBloggerError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except Exception:
        logger.exception("unexpected error in the Blogger")
        return 1


def _mode_name(args: argparse.Namespace) -> str:
    """The run mode, as written in the run header of blogger.log."""
    if args.reset_ledger:
        return "reset ledger"
    if args.testconn:
        return "connection test"
    if args.dry_run:
        return "dry run"
    return "publish"


def _real_publisher(config: ProjectConfig) -> Publisher:
    """The platform publisher, built from the credentials in the environment (BL-25)."""
    require_credentials(config, os.environ)
    return make_publisher(config, os.environ)


def _reset(paths: ProjectPaths) -> int:
    logger = logging.getLogger(LOGGER_NAME)
    # The chronicle is read only to check the story id. It is not modified (BL-28).
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load(paths.ledger, chronicle.story.id)
    ledger.reset()
    ledger.save()
    logger.info("ledger reset: every entry is unpublished and the time adjustment is 0s")
    return 0


def _testconn(paths: ProjectPaths, publisher: Publisher | None) -> int:
    """Check the connection. Needs project.yaml and credentials, not the chronicle (CLI-4)."""
    logger = logging.getLogger(LOGGER_NAME)
    config = load_project_config(paths)
    result = (publisher or _real_publisher(config)).healthcheck()
    for line in result.details:
        logger.info("%s", line)
    if result.ok:
        logger.info("connection check passed")
        return 0
    logger.error("connection check failed")
    return 1


def _publish(paths: ProjectPaths, dry_run: bool, publisher: Publisher | None) -> int:
    config = load_project_config(paths)

    if dry_run or config.publishing.dry_run:
        chronicle = load_yaml(paths.chronicle, Chronicle)
        if paths.ledger.is_file():
            LedgerFile.load(paths.ledger, chronicle.story.id)  # story check only; never created
        return run_dry(chronicle, DryRunPublisher())

    origin = require_origin(config)
    publisher = publisher or _real_publisher(config)
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    return run_publish(
        chronicle, ledger, origin=origin, platform=config.platform, publisher=publisher
    )


if __name__ == "__main__":
    raise SystemExit(main())
