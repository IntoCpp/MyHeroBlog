"""Phase 0 smoke test: the package imports and both entry points are callable."""

import microblogger
from microblogger.blogger import cli as blogger_cli
from microblogger.generator import cli as generator_cli


def test_package_version_is_set():
    assert microblogger.__version__ == "0.1.0"


def test_entry_points_are_callable():
    assert callable(blogger_cli.main)
    assert callable(generator_cli.main)
