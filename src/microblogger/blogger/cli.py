"""Command-line entry point for the Blogger (mb-blog). Design §6.1.

Usage:
  mb-blog PROJECT_DIR [-v]                      publish due entries (or a dry run, if
                                                project.yaml says so)
  mb-blog PROJECT_DIR [-v] --dry-run            list the posts in order, publish nothing
  mb-blog PROJECT_DIR [-v] --delete-posts --yes delete every post of the story's accounts,
                                                and their likes, reposts and follows of
                                                each other (MM mode)
  mb-blog PROJECT_DIR [-v] --reset-ledger --yes restore the ledger to a first-run state
                                                (refused while posts are not deleted)
  mb-blog PROJECT_DIR [-v] --testconn           log in, read the profile, post nothing
  mb-blog PROJECT_DIR [-v] --shift-missed       move the rest of the story by the time missed,
                                                instead of catching up; post nothing (BL-33)

Exit codes: 0 success or nothing due; 1 a stated error or a failed entry; 2 bad arguments.
"""

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence

from microblogger.blogger.accounts import (
    Accounts,
    build_accounts,
    handles_of,
    require_all_credentials,
    single_publisher_accounts,
)
from microblogger.blogger.config import require_origin
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.runner import run_delete, run_dry, run_publish, run_shift
from microblogger.blogger.scheduler import next_entry
from microblogger.blogger.selection import publishable
from microblogger.common.env import load_dotenv_file, secret_values
from microblogger.common.errors import ConfigError, MicroBloggerError
from microblogger.common.files import ProjectPaths, load_yaml, resolve_project_paths
from microblogger.common.logging_setup import LOGGER_NAME, log_run_start, setup_logging
from microblogger.common.models import Chronicle, ProjectConfig
from microblogger.common.project import load_project
from microblogger.generator.agent_runner import OpenAIStageRunner, StageRunner
from microblogger.generator.pipeline import run_generator
from microblogger.publishing.base import Publisher
from microblogger.publishing.dry_run import DryRunPublisher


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
        help=(
            "delete every post of the story's accounts (and, in MM mode, their likes, reposts "
            "and follows of each other), to start the story again (needs --yes)"
        ),
    )
    modes.add_argument(
        "--reset-ledger",
        action="store_true",
        help="set every ledger entry to unpublished and the time adjustment to 0s (needs --yes)",
    )
    modes.add_argument(
        "--shift-missed",
        action="store_true",
        help=(
            "after a pause: move the rest of the story later by the time missed, instead of "
            "catching up the missed entries one by one; post nothing"
        ),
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
    publishers: Mapping[str, Publisher] | None = None,
) -> int:
    """Run mb-blog. Tests pass publisher (one fake for every account) or publishers (a fake per
    character id) instead of the real Bluesky publishers."""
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
    mode = _mode_name(args)
    # A publish run that does nothing writes one line, without the header (MC-32).
    log_run_start("mb-blog", mode, paths.root, deferred=mode == "publish")
    logger = logging.getLogger(LOGGER_NAME)
    fakes = _fake_accounts(publisher, publishers)
    try:
        if args.reset_ledger:
            return _reset(paths)
        if args.delete_posts:
            return _delete(paths, fakes)
        if args.testconn:
            return _testconn(paths, fakes)
        if args.shift_missed:
            return _shift(paths)
        return _publish(
            paths, dry_run=args.dry_run, fakes=fakes, generator_runner=generator_runner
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
        return load_project(paths).verbose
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
    if args.shift_missed:
        return "shift missed"
    if args.dry_run:
        return "dry run"
    return "publish"


FakeAccounts = tuple[Publisher | None, Mapping[str, Publisher] | None]


def _fake_accounts(
    publisher: Publisher | None, publishers: Mapping[str, Publisher] | None
) -> FakeAccounts:
    return (publisher, publishers)


def _accounts(config: ProjectConfig, fakes: FakeAccounts) -> Accounts:
    """The publishers of the story's accounts, after the credential check (MC-7, BL-25)."""
    require_all_credentials(config, os.environ)
    publisher, publishers = fakes
    if publishers is not None:
        return build_accounts(config, os.environ, factory=lambda c: publishers[c.id])
    if publisher is not None:
        return single_publisher_accounts(config, os.environ, publisher)
    return build_accounts(config, os.environ)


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


def _delete(paths: ProjectPaths, fakes: FakeAccounts) -> int:
    """Delete the story's posts on every account, and record it in the ledger (MC-30).
    Not in a dry run. Uses every listed character, enabled or not: a disabled character's
    earlier posts are deleted too, so its credentials are needed (MC-7, MC-35)."""
    config = load_project(paths)
    if config.publishing.dry_run:
        raise ConfigError(
            "project.yaml has publishing.dry_run: true, so no post is deleted. "
            "Set it to false to delete posts."
        )
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    return run_delete(ledger, _accounts(config, fakes), config)


def _shift(paths: ProjectPaths) -> int:
    """--shift-missed (BL-33). Needs the origin and the chronicle, not the credentials: it posts
    nothing (MC-7). Not in a dry run."""
    config = load_project(paths).enabled_only()
    if config.publishing.dry_run:
        raise ConfigError(
            "project.yaml has publishing.dry_run: true; a dry run has no schedule to shift."
        )
    origin = require_origin(config)
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    return run_shift(chronicle, ledger, origin, config)


def _testconn(paths: ProjectPaths, fakes: FakeAccounts) -> int:
    """Check the account of every enabled character. Needs project.yaml and credentials, not the
    chronicle (CLI-4, MC-7)."""
    logger = logging.getLogger(LOGGER_NAME)
    config = load_project(paths).enabled_only()
    accounts = _accounts(config, fakes)
    ok = True
    for publisher, character_ids in accounts.groups():
        logger.info("account of %s:", ", ".join(character_ids))
        result = publisher.healthcheck()
        for line in result.details:
            logger.info("  %s", line)
        ok = ok and result.ok
    if ok:
        logger.info("connection check passed")
        return 0
    logger.error("connection check failed")
    return 1


def _unpublished_count(paths: ProjectPaths, config: ProjectConfig) -> int:
    """Publishable entries still to publish, from the next one on (0 if no chronicle).

    Held-back entries (MC-29) are not counted: they wait for a reset.
    """
    if not paths.chronicle.is_file():
        return 0
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    entries = publishable(chronicle, config)
    first = next_entry(entries, ledger)
    if first is None:
        return 0
    rest = entries[entries.index(first) :]
    return sum(1 for entry in rest if ledger.get(entry.entry_id).status != "published")


def continue_story(
    paths: ProjectPaths, config: ProjectConfig, generator_runner: StageRunner | None = None
) -> None:
    """Run the next mb-generate part when the publishing queue runs low (project.yaml).

    A failure is logged and publishing goes on with the entries already in the chronicle.
    """
    logger = logging.getLogger(LOGGER_NAME)
    unpublished = _unpublished_count(paths, config)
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
    fakes: FakeAccounts,
    generator_runner: StageRunner | None = None,
) -> int:
    # A disabled character is treated as not listed (MC-35).
    config = load_project(paths).enabled_only()

    if dry_run or config.publishing.dry_run:
        chronicle = load_yaml(paths.chronicle, Chronicle)
        if paths.ledger.is_file():
            LedgerFile.load(paths.ledger, chronicle.story.id)  # story check only; never created
        handles = handles_of(config, os.environ)
        for character in config.characters:
            handles.setdefault(character.id, f"<{character.handle_env}>")
        return run_dry(chronicle, config, handles, DryRunPublisher())

    origin = require_origin(config)
    accounts = _accounts(config, fakes)
    if config.auto_continue:
        continue_story(paths, config, generator_runner)
    chronicle = load_yaml(paths.chronicle, Chronicle)
    ledger = LedgerFile.load_or_create(paths.ledger, chronicle.story.id)
    return run_publish(chronicle, ledger, origin=origin, config=config, accounts=accounts)


if __name__ == "__main__":
    raise SystemExit(main())
