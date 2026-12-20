"""Command-line entry point for the Story Generator (mb-generate). Design §5.1.

Usage: mb-generate PROJECT_DIR [-v] [--redo-from N] [--allow-mixed-settings]
Exit codes: 0 success; 1 a stated error (details in the console and generator.log); 2 bad arguments.
"""

import argparse
import logging
import sys
from collections.abc import Sequence

from microblogger.common.env import load_dotenv_file, secret_values
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import resolve_project_paths
from microblogger.common.logging_setup import LOGGER_NAME, log_run_start, setup_logging
from microblogger.generator.agent_runner import OpenAIStageRunner, StageRunner
from microblogger.generator.pipeline import run_generator


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mb-generate",
        description=(
            "Generate the next part of the story chronicle for one project folder. Reads "
            "project.yaml and the source document, runs the AI stages on the next part of the "
            "source (three stages, plus the interactions stage in MM mode; stages with a cache "
            "file are reused), appends the part to chronicle.yaml, and records the progress. "
            "When a character's regenerate label changed, the run regenerates one part of that "
            "character instead. Run again to continue; the story is complete when the whole "
            "source is used."
        ),
    )
    parser.add_argument("project_dir", help="project folder that contains project.yaml")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="also show debug details in the console and in generator.log",
    )
    parser.add_argument(
        "--redo-from",
        type=int,
        metavar="N",
        help=(
            "generate part N and every later part again: their caches are deleted and the "
            "chronicle is cut back to where part N started"
        ),
    )
    parser.add_argument(
        "--allow-mixed-settings",
        action="store_true",
        help=(
            "continue even if the model or prompt differs from the last part (the story then "
            "mixes settings)"
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None, runner: StageRunner | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv_file()

    try:
        paths = resolve_project_paths(args.project_dir)
    except MicroBloggerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code

    setup_logging(paths.root, "generator.log", verbose=args.verbose, secrets=secret_values())
    log_run_start("mb-generate", "generate chronicle", paths.root)
    logger = logging.getLogger(LOGGER_NAME)
    try:
        run_generator(
            paths.root,
            runner or OpenAIStageRunner(),
            redo_from=args.redo_from,
            allow_mixed_settings=args.allow_mixed_settings,
        )
    except MicroBloggerError as exc:
        logger.error("%s", exc)
        return exc.exit_code
    except Exception:
        logger.exception("unexpected error in the Story Generator")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
