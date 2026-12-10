"""Command-line entry point for the Blogger (mb-blog). Design §6.1.

Usage:
  mb-blog PROJECT_DIR [-v]                      publish due entries (or a dry run, if
                                                project.yaml says so)
  mb-blog PROJECT_DIR [-v] --dry-run            list the posts in order, publish nothing
  mb-blog PROJECT_DIR [-v] --delete-posts --yes delete the platform posts of the ledger
  mb-blog PROJECT_DIR [-v] --reset-ledger --yes restore the ledger to a first-run state
                                                (refused while posts are not deleted)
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
from microblogger.blogger.runner import run_delete, run_dry, run_publish
from microblogger.common.env import load_dotenv_file, secret_values
from microblogger.common.errors import ConfigError, MicroBloggerError
from microblogger.common.files import ProjectPaths, load_yaml, resolve_project_paths
from microblogger.common.logging_setup import LOGGER_NAME, log_run_start, setup_logging
from microblogger.common.models import Chronicle, ProjectConfig
from microblogger.generator.agent_runner import OpenAIStageRunner, StageRunner
from microblogger.generator.pipeline import run_generator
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
        "--delete-posts",
        action="store_true",
        help="delete from the platform every post recorded in the ledger (needs --yes)",
    )
    modes.add_argument(
        "--reset-ledger",
        action="store_true",
        help="set every ledger entry to unpublished and the time adjustment to 0s (needs --yes)",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="confirm the deletion or the reset; required with --delete-posts and --reset-ledger",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    publisher: Publisher | None = None,
    generator_runner: StageRunner | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.reset_ledger and not args.yes:
        parser.error("--reset-ledger requires --yes")
    if args.delete_posts and not args.yes:
        parser.error("--delete-posts requires --yes")
    if args.yes and not (args.reset_ledger or args.delete_posts):
        parser.error("--yes is only valid with --reset-ledger or --delete-posts")

    load_dotenv_file()

    try:
        paths = resolve_project_paths(args.project_dir)
    except MicroBloggerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code

    verbose = args.verbose or _project_verbose(paths)
    setup_logging(paths.root, "blogger.log", verbose=verbose, secrets=secret_values())
    log_run_start("mb-blog", _mode_name(args), paths.root)
    logger = logging.getLogger(LOGGER_NAME)
    try:
        if args.reset_ledger:
            return _reset(paths)
        if args.delete_posts:
            return _delete(paths, publisher)
        if args.testconn:
            return _testconn(paths, publisher)
        return _publish(
            paths, dry_run=args.dry_run, publisher=publisher, generator_runner=generator_runner
        )
    except MicroBloggerError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except Exception:
        logger.exception("unexpected error in the Blogger")
        return 1


def _project_verbose(paths: ProjectPaths) -> bool:
    """The verbose setting of project.yaml, read before logging starts (so -v is not needed).

    An unreadable project.yaml counts as false here. The run then loads the file again and
    reports the error through the log as usual.
    """
    try:
        return load_project_config(paths).verbose
    except MicroBloggerError:
        return False


def _mode_name(args: argparse.Namespace) -> str:
    """The run mode, as written in the run header of blogger.log."""
    if args.reset_ledger:
        return "reset ledger"
    if args.delete_posts:
        return "delete posts"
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
    # A reset forgets the post IDs. Posts that are still on the platform would then be posted
    # again by the next publish run, so the reset is refused until they are deleted.
    remaining = ledger.undeleted_post_ids()
    if remaining:
        raise ConfigError(
            f"{len(remaining)} post(s) are still on the platform ({', '.join(remaining)}). "
            "Run mb-blog PROJECT_DIR --delete-posts --yes first, then reset."
        )
    ledger.reset()
    ledger.save()
    logger.info("ledger reset: every entry is unpublished and the time adjustment is 0s")
    return 0


def _delete(paths: ProjectPaths, publisher: Publisher | None) -> int:
    """Delete the platform posts recorded in the ledger. Needs the real account (not a dry run)."""
    config = load_project_config(paths)
    if config.publishing.dry_run:
        raise ConfigError(
            "project.yaml has publishing.dry_run: true, so no post is deleted. "
            "Set it to false to delete posts."
        )
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    if ledger.undeleted_post_ids() == []:
        logging.getLogger(LOGGER_NAME).info("no posts to delete")
        return 0
    publisher = publisher or _real_publisher(config)
    return run_delete(ledger, publisher)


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


def _unpublished_count(paths: ProjectPaths) -> int:
    """Entries of the chronicle that the ledger does not record as published (0 if no chronicle)."""
    if not paths.chronicle.is_file():
        return 0
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    return sum(1 for entry in chronicle.entries if ledger.get(entry.entry_id).status != "published")


def continue_story(
    paths: ProjectPaths, config: ProjectConfig, generator_runner: StageRunner | None = None
) -> None:
    """Run the next mb-generate part when the publishing queue runs low (project.yaml).

    A failure is logged and publishing goes on with the entries already in the chronicle.
    """
    logger = logging.getLogger(LOGGER_NAME)
    unpublished = _unpublished_count(paths)
    if unpublished >= config.continue_when_unpublished_below:
        return
    logger.info(
        "auto-continue: %d unpublished entries, below %d; generating the next part",
        unpublished,
        config.continue_when_unpublished_below,
    )
    try:
        result = run_generator(paths.root, generator_runner or OpenAIStageRunner())
    except MicroBloggerError as exc:
        logger.error("auto-continue failed: %s Publishing goes on with the entries present.", exc)
        return
    if result.complete:
        logger.info("auto-continue: the story is complete; no more parts to generate")


def _publish(
    paths: ProjectPaths,
    dry_run: bool,
    publisher: Publisher | None,
    generator_runner: StageRunner | None = None,
) -> int:
    config = load_project_config(paths)

    if dry_run or config.publishing.dry_run:
        chronicle = load_yaml(paths.chronicle, Chronicle)
        if paths.ledger.is_file():
            LedgerFile.load(paths.ledger, chronicle.story.id)  # story check only; never created
        return run_dry(chronicle, DryRunPublisher())

    origin = require_origin(config)
    publisher = publisher or _real_publisher(config)
    if config.auto_continue:
        continue_story(paths, config, generator_runner)
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    return run_publish(
        chronicle, ledger, origin=origin, platform=config.platform, publisher=publisher
    )


if __name__ == "__main__":
    raise SystemExit(main())
