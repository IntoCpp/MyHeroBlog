"""Exception hierarchy for both utilities (design §4.4).

Every error that stops a run derives from MicroBloggerError. Each main() catches it,
logs the message, and returns exit_code. Argparse usage errors use exit code 2 instead.
"""


class MicroBloggerError(Exception):
    """Base class for errors that stop a run with a readable message."""

    exit_code = 1


class ConfigError(MicroBloggerError):
    """Project configuration is invalid or incomplete (for example a missing origin or credential)."""


class FileMissingError(MicroBloggerError):
    """A required file or folder does not exist (ERR-2). The message includes the path."""


class ValidationError(MicroBloggerError):
    """A file fails schema or rule checks (ERR-1). The message names the file and the field."""


class GenerationError(MicroBloggerError):
    """The Story Generator cannot produce a valid chronicle (ERR-3)."""


class LedgerMismatchError(MicroBloggerError):
    """The publication ledger belongs to a different story than the chronicle."""


class PublishError(MicroBloggerError):
    """A publish run ended with unresolved failed entries (ERR-4)."""
