"""Logging for both utilities (design §4.3, requirements NFR-8, BL-26, CLI-3).

One logger, "microblogger", with a console handler and a file handler in the project folder.
Both handlers drop DEBUG records unless verbose is on, so log_verbose() writes only with -v.
Every record passes through a RedactingFilter that masks known secrets.
"""

import logging
import re
import sys
from collections.abc import Iterable
from pathlib import Path

LOGGER_NAME = "microblogger"
REDACTED = "***"
_FORMAT = "%(asctime)s %(levelname)s %(message)s"

# Shapes of secrets that are never configured by name: a Bluesky app password
# (xxxx-xxxx-xxxx-xxxx) and an OpenAI API key (sk-...).
_SECRET_SHAPES = (
    re.compile(r"\b[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
)


def _longest_first(secrets: Iterable[str]) -> list[str]:
    """Non-empty secrets, longest first, so a secret that contains a shorter one is masked whole."""
    return sorted({secret for secret in secrets if secret}, key=len, reverse=True)


def _replace_secrets(text: str, ordered_secrets: Iterable[str]) -> str:
    for secret in ordered_secrets:
        text = text.replace(secret, REDACTED)
    return text


def mask_secrets(text: str, secrets: Iterable[str]) -> str:
    """Replace every occurrence of the given secret values in text with REDACTED."""
    return _replace_secrets(text, _longest_first(secrets))


class RedactingFilter(logging.Filter):
    """Mask configured secret values and secret-shaped strings in log messages."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = _longest_first(secrets)

    def filter(self, record: logging.LogRecord) -> bool:
        message = _replace_secrets(record.getMessage(), self._secrets)
        for shape in _SECRET_SHAPES:
            message = shape.sub(REDACTED, message)
        record.msg = message
        record.args = ()
        return True


def setup_logging(
    project_dir: str | Path,
    log_name: str,
    verbose: bool = False,
    secrets: Iterable[str] = (),
) -> logging.Logger:
    """Configure the utility logger for one run. Calling it again replaces the handlers.

    log_name is "generator.log" or "blogger.log" (ERR-6, NFR-8).
    """
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    level = logging.DEBUG if verbose else logging.INFO
    redactor = RedactingFilter(secrets)
    formatter = logging.Formatter(_FORMAT)

    # The console may use a legacy code page (Windows) that cannot show every character of a post.
    # Such characters are replaced on screen; the log file is UTF-8 and keeps them.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    console = logging.StreamHandler(sys.stdout)
    file_handler = logging.FileHandler(Path(project_dir) / log_name, encoding="utf-8")
    for handler in (console, file_handler):
        handler.setLevel(level)
        handler.addFilter(redactor)
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def log_run_start(tool: str, mode: str, project_dir: str | Path) -> None:
    """Write a header that marks the start of one run, so runs are easy to find in the log file."""
    logger = logging.getLogger(LOGGER_NAME)
    rule = "=" * 72
    logger.info("")
    logger.info(rule)
    logger.info("%s started: %s", tool, mode)
    logger.info("project: %s", Path(project_dir).name)
    logger.info(rule)


def log_verbose(text: str) -> None:
    """Emit a debug line. It appears only when setup_logging ran with verbose=True."""
    logging.getLogger(LOGGER_NAME).debug("%s", text)
