import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from gui_data import anyio_backend  # noqa: F401 - fixture

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.lock import LOCK_NAME, ProjectLock
from microblogger.gui.runner import (
    ActionRefused,
    ProjectRunner,
    ToolResult,
    parse_step,
)

NOW = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _lock(folder: Path) -> ProjectLock:
    return ProjectLock(folder, exists=lambda pid: pid == 4242, booted=lambda: None)


class FakeSpawn:
    def __init__(self, result: ToolResult, pid: int = 4242) -> None:
        self.result = result
        self.pid = pid
        self.calls: list[list[str]] = []
        self.lock_seen: str | None = None

    async def __call__(self, args, started) -> ToolResult:
        self.calls.append(list(args))
        started(self.pid)
        lock = Path(args[1]) / LOCK_NAME if len(args) > 1 else None
        self.lock_seen = lock.read_text() if lock and lock.exists() else None
        return self.result


def _step_line(**fields) -> ToolResult:
    data = {"result": "nothing_due", "exit_code": 0, "entry": None, "due": None,
            "missed": None, "reason": None, "process": None, **fields}
    return ToolResult(0, ["INFO something", json.dumps(data)])


def _runner(folder: Path, spawn) -> ProjectRunner:
    return ProjectRunner(folder, spawn, clock=lambda: NOW, lock_factory=_lock)


def test_parse_step_line_and_crash() -> None:
    """The step's result line is read; a crash without it counts as error.

    Expected: busy text; error with exit code and last line.
    If it fails: runner.parse_step.
    """
    assert parse_step(_step_line(result="busy", process=7)).describe() == (
        "skipped: the project is busy (process 7)"
    )
    crash = parse_step(ToolResult(3, ["Traceback", "KeyError: x"]))
    assert crash.result == "error" and crash.exit_code == 3 and crash.reason == "KeyError: x"


@pytest.mark.anyio
async def test_check_results_drive_running(project_dir: Path) -> None:
    """Step results keep or stop the running flag (design §17.3); Run clears the last block.

    Expected: next_entry and busy keep running; blocked stops and is kept.
    If it fails: runner.ProjectRunner.check / apply / start.
    """
    spawn = FakeSpawn(_step_line(result="next_entry", entry="e-0002"))
    runner = _runner(project_dir, spawn)
    runner.state.running = True
    await runner.check()
    assert runner.state.running and spawn.calls[0][0] == "microblogger.blogger.step"
    assert spawn.calls[0][-1] == "--json"
    spawn.result = _step_line(result="busy", process=9)
    await runner.check()
    assert runner.state.running and "busy (process 9)" in runner.state.last_result
    spawn.result = _step_line(result="blocked", exit_code=1, reason="dry run")
    await runner.check()
    assert not runner.state.running and runner.state.last_block == "dry run"
    runner.start(10, first_check_now=False)
    assert runner.state.last_block is None
    runner.shutdown()


@pytest.mark.anyio
async def test_done_stops(project_dir: Path) -> None:
    """A done result stops running.

    Expected: running is False.
    If it fails: runner.ProjectRunner.apply.
    """
    runner = _runner(project_dir, FakeSpawn(_step_line(result="done")))
    runner.state.running = True
    await runner.check()
    assert not runner.state.running


@pytest.mark.anyio
async def test_tool_runs_under_lock_naming_the_subprocess(project_dir: Path) -> None:
    """A tool runs under the project lock naming the subprocess; verbose once adds -v.

    Expected: The lock holds the subprocess id during the run and is gone after.
    If it fails: runner.ProjectRunner.run_tool, common/lock.py.
    """
    spawn = FakeSpawn(ToolResult(0, ["ok"]))
    runner = _runner(project_dir, spawn)
    runner.verbose_once = True
    await runner.run_tool("microblogger.blogger", ["--testconn"], "testing")
    assert '"process": 4242' in spawn.lock_seen
    assert spawn.calls[0][-1] == "-v" and not runner.verbose_once
    assert not (project_dir / LOCK_NAME).exists()


@pytest.mark.anyio
async def test_stopped_only_and_busy_lock_refused(project_dir: Path) -> None:
    """Stopped-only actions are refused while running; a live lock refuses any action.

    Expected: ActionRefused with the GUI-14 and GUI-25 messages.
    If it fails: runner.ProjectRunner.run_tool.
    """
    runner = _runner(project_dir, FakeSpawn(ToolResult(0, [])))
    runner.state.running = True
    with pytest.raises(ActionRefused, match="Stop the project first"):
        await runner.run_tool("microblogger.blogger", ["--reset-ledger", "--yes"], "x", True)
    runner.state.running = False
    (project_dir / LOCK_NAME).write_text(
        json.dumps({"process": 4242, "taken_at": NOW.isoformat()}), encoding="utf-8"
    )
    with pytest.raises(ActionRefused, match="busy \\(process 4242\\)"):
        await runner.run_tool("microblogger.blogger", [], "publishing")


def test_reset_failed_entry_in_process(project_dir: Path) -> None:
    """Reset failed entry sets the entry back to unpublished under the lock.

    Expected: Status unpublished; no lock left.
    If it fails: runner.ProjectRunner.reset_failed_entry.
    """
    ledger_path = project_dir / "publication-ledger.yaml"
    ledger = LedgerFile.load(ledger_path, "gift-of-the-magi-della")
    ledger.mark_failed("e-0001", "rejected", permanent=True, attempts=1)
    ledger.save()
    runner = _runner(project_dir, FakeSpawn(ToolResult(0, [])))
    runner.reset_failed_entry("e-0001")
    assert LedgerFile.load(ledger_path, "gift-of-the-magi-della").get("e-0001").status == (
        "unpublished"
    )
    assert not (project_dir / LOCK_NAME).exists()


def test_set_origin_keeps_comments(project_dir: Path) -> None:
    """Set origin writes publishing.origin with the comment-keeping save.

    Expected: The new origin and the comments are in the file.
    If it fails: runner.ProjectRunner.set_origin.
    """
    runner = _runner(project_dir, FakeSpawn(ToolResult(0, [])))
    runner.set_origin("2027-01-01T08:00:00Z")
    text = (project_dir / "project.yaml").read_text(encoding="utf-8")
    assert '2027-01-01T08:00:00Z' in text and "# Wall-clock time zero" in text
