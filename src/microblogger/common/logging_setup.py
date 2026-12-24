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


def close_logging() -> None:
    """Close the handlers of the utility logger, so no log file stays open (a process that runs
    several tool runs, such as publish_until_done.py: Windows cannot rename an open file)."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


# Pass as extra= to a log call that alone should not make a run write its header (MC-32).
QUIET = {"quiet": True}


def _header_lines(tool: str, mode: str, project_dir: str | Path) -> list[str]:
    rule = "=" * 72
    return ["", rule, f"{tool} started: {mode}", f"project: {Path(project_dir).name}", rule]


def log_run_start(
    tool: str, mode: str, project_dir: str | Path, *, deferred: bool = False
) -> None:
    """Write a header that marks the start of one run, so runs are easy to find in the log file.

    deferred=True writes it only just before the first record that is not marked QUIET. A run
    that logs only quiet lines (for example "nothing is due yet") then writes no header (MC-32).
    """
    logger = logging.getLogger(LOGGER_NAME)
    lines = _header_lines(tool, mode, project_dir)
    if not deferred:
        for line in lines:
            logger.info("%s", line)
        return
    # On the handlers, not the logger: a logger's filters do not see the records of its child
    # loggers (microblogger.blogger...), and those reach the handlers too.
    header = _DeferredHeader(logger, lines)
    for handler in logger.handlers:
        for existing in [f for f in handler.filters if isinstance(f, _DeferredHeader)]:
            handler.removeFilter(existing)
        handler.addFilter(header)


class _DeferredHeader(logging.Filter):
    """Holds the run header back until the first record that is not quiet.

    One instance sits on every handler. The first record that some handler writes and that is
    not quiet sends the header to every handler, once. The filter then stays in place but lets
    everything through: removing it while the handler runs its filters would skip the next one
    (the secret redactor).
    """

    def __init__(self, logger: logging.Logger, lines: list[str]) -> None:
        super().__init__()
        self._logger = logger
        self._lines = lines
        self._done = False

    def filter(self, record: logging.LogRecord) -> bool:
        if self._done or getattr(record, "quiet", False):
            return True
        shown = min((handler.level for handler in self._logger.handlers), default=0)
        if record.levelno < shown:
            return True  # a debug line that no handler writes (verbose is off)
        self._done = True
        for line in self._lines:
            header = self._logger.makeRecord(
                self._logger.name, logging.INFO, record.pathname, record.lineno, "%s", (line,),
                None,
            )
            for handler in self._logger.handlers:
                if header.levelno >= handler.level:
                    handler.handle(header)
        return True


def log_verbose(text: str) -> None:
    """Emit a debug line. It appears only when setup_logging ran with verbose=True."""
    logging.getLogger(LOGGER_NAME).debug("%s", text)
