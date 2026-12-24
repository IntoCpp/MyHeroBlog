"""Fixtures of the GUI tests: a live (not dry-run) copy of the sample project, and the
environment with its credentials. No browser, no sleep, no wall clock, no network."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from microblogger.common.project_writer import save_project

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)  # one hour after the sample's origin
ENV = {
    "BLUESKY_HANDLE_FOR_TES_A": "a.example",
    "BLUESKY_APP_PASSWORD_FOR_TES_A": "secret-a",
}


@pytest.fixture
def live_project(project_dir: Path) -> Path:
    save_project(project_dir / "project.yaml", {"publishing": {"dry_run": False}})
    return project_dir


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
