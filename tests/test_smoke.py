"""Phase 0 smoke test: the package imports and both entry points are callable."""

import microblogger
from microblogger.blogger import cli as blogger_cli
from microblogger.generator import cli as generator_cli


def test_package_version_is_set():
    """Checks that the package imports and reports its version (0.1.0).

    Expected: microblogger.__version__ is "0.1.0".
    If it fails: the version in src/microblogger/__init__.py and pyproject.toml were changed without
    updating this test. Or the package does not import at all.
    """
    assert microblogger.__version__ == "0.1.0"


def test_entry_points_are_callable():
    """Checks that both command-line entry points (mb-generate and mb-blog) can be imported and
    are callable, which means the package is wired up.

    Expected: blogger_cli.main and generator_cli.main are callable.
    If it fails: a module import is broken, or the entry point function was renamed. Check the
    [project.scripts] section of pyproject.toml.
    """
    assert callable(blogger_cli.main)
    assert callable(generator_cli.main)
