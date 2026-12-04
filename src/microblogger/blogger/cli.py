"""Command-line entry point for the Blogger (mb-blog).

Phase 0 stub: prints the package version and exits 0. Argument parsing is added in Phase 3.
"""

from microblogger import __version__


def main() -> int:
    print(f"mb-blog {__version__} (stub: not yet implemented)")
    return 0
