"""Command-line entry point for the Story Generator (mb-generate).

Phase 0 stub: prints the package version and exits 0. Argument parsing is added in Phase 2.
"""

from microblogger import __version__


def main() -> int:
    print(f"mb-generate {__version__} (stub: not yet implemented)")
    return 0
