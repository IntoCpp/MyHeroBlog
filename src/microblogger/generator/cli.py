"""Command-line entry point for the Story Generator (mb-generate). Design §5.1.

Usage: mb-generate PROJECT_DIR [-v]
Exit codes: 0 success; 1 a stated error (details in the console and generator.log); 2 bad arguments.
"""

import argparse
import logging
import os
import sys
from collections.abc import Sequence

from microblogger.common.env import load_dotenv_file
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import resolve_project_paths
from microblogger.common.logging_setup import LOGGER_NAME, setup_logging
from microblogger.generator.agent_runner import StageRunner, UnavailableRunner
from microblogger.generator.pipeline import run_generator

_SECRET_NAME_PARTS = ("PASSWORD", "API_KEY", "TOKEN", "SECRET")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mb-generate",
        description=(
            "Generate a story chronicle for one project folder. Reads generation-request.yaml "
            "and the source document, runs the three AI stages (stages with a cache file are "
            "reused), and writes chronicle.yaml."
        ),
    )
    parser.add_argument("project_dir", help="project folder that contains generation-request.yaml")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="also show debug details in the console and in generator.log",
    )
    return parser


_MIN_SECRET_LENGTH = 6  # shorter values would mask ordinary text in the logs


def _secret_values() -> list[str]:
    return [
        value
        for name, value in os.environ.items()
        if any(part in name.upper() for part in _SECRET_NAME_PARTS)
        and len(value) >= _MIN_SECRET_LENGTH
    ]


def main(argv: Sequence[str] | None = None, runner: StageRunner | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv_file()

    try:
        paths = resolve_project_paths(args.project_dir)
    except MicroBloggerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code

    setup_logging(paths.root, "generator.log", verbose=args.verbose, secrets=_secret_values())
    logger = logging.getLogger(LOGGER_NAME)
    try:
        run_generator(paths.root, runner or UnavailableRunner())
    except MicroBloggerError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except Exception:
        logger.exception("unexpected error in the Story Generator")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
