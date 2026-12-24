"""Running projects and their actions (requirements GUI-14 to GUI-20, GUI-24 to GUI-26; design
§17.3).

One ProjectRunner per project. While the project runs, a check starts one interval after the
previous check ended (an asyncio task, armed again when the check ends; the same rule as the
script's sleep). A check runs `python -m microblogger.blogger.step PROJECT_DIR --json` and reads
its one result line. Only one action runs at a time; the stopped-only actions are refused while
the project runs. Every tool runs as a subprocess of the app's own interpreter, from the
repository folder, so .env is read by the tool as usual. No NiceGUI here.
"""

import asyncio
import json
import os
import sys
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.clock import utc_now
from microblogger.common.files import load_yaml, resolve_project_paths
from microblogger.common.lock import LockBusy, ProjectLock
from microblogger.common.models import Chronicle
from microblogger.common.project_writer import save_project

STEP = "microblogger.blogger.step"
BLOGGER = "microblogger.blogger"
GENERATOR = "microblogger.generator"
STOPPED_FIRST = "Stop the project first"


class ActionRefused(Exception):  # noqa: N818 - the message is shown as is
    pass


@dataclass
class ToolResult:
    code: int
    output: list[str]

    @property
    def last_line(self) -> str:
        return next((line for line in reversed(self.output) if line.strip()), "")


@dataclass
class StepOutcome:
    result: str
    exit_code: int = 0
    entry: str | None = None
    due: str | None = None
    missed: int | None = None
    reason: str | None = None
    process: int | None = None

    @property
    def stops(self) -> bool:
        return self.result in ("blocked", "done")

    def describe(self) -> str:
        if self.result == "busy":
            return f"skipped: the project is busy (process {self.process})"
        text = f"{self.result} (exit {self.exit_code})"
        return f"{text}: {self.reason}" if self.reason else text


def parse_step(result: ToolResult) -> StepOutcome:
    """The step's result line (the last line of its output). A run that ends without one (a
    crash) counts as "error", with its exit code and last output line as the reason."""
    for line in reversed(result.output):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
                return StepOutcome(**{k: data.get(k) for k in StepOutcome.__dataclass_fields__})
            except (ValueError, TypeError):
                break
    return StepOutcome("error", result.code, reason=result.last_line or "no result line")


# A Spawn runs one command (module and arguments) and returns its exit code and output. It calls
# started(pid) once the process exists, so the lock can name it.
Spawn = Callable[[Sequence[str], Callable[[int], None]], Awaitable[ToolResult]]


def subprocess_spawn(cwd: Path, on_line: Callable[[str], None] | None = None) -> Spawn:
    async def spawn(args: Sequence[str], started: Callable[[int], None]) -> ToolResult:
        env = dict(os.environ, PYTHONUTF8="1")
        # A module name runs with -m; a path to a .py file (a script of scripts/) runs as is.
        command = list(args) if args[0].endswith(".py") else ["-m", *args]
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            *command,
            cwd=str(cwd),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        started(process.pid)
        output: list[str] = []
        assert process.stdout is not None
        async for raw in process.stdout:
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            output.append(line)
            if on_line is not None:
                on_line(line)
        code = await process.wait()
        return ToolResult(code, output)

    return spawn


@dataclass
class RunnerState:
    running: bool = False
    interval_minutes: int = 10
    activity: str = "idle"  # idle, checking, publishing, generating, deleting, ...
    last_check: datetime | None = None
    next_check: datetime | None = None
    last_result: str | None = None  # one line, for the overview
    last_block: str | None = None  # reason of the last "blocked" step; cleared by Run
    output: list[str] = field(default_factory=list)  # output of the last tool run


class ProjectRunner:
    def __init__(
        self,
        project_dir: str | Path,
        spawn: Spawn,
        on_change: Callable[[], None] = lambda: None,
        clock: Callable[[], datetime] = utc_now,
        lock_factory: Callable[[Path], ProjectLock] = ProjectLock,
    ) -> None:
        self.project_dir = Path(project_dir)
        self.spawn = spawn
        self.on_change = on_change
        self.clock = clock
        self.lock_factory = lock_factory
        self.state = RunnerState()
        self._task: asyncio.Task | None = None
        self.verbose_once = False

    # --- running ---------------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self.state.activity != "idle"

    def start(self, interval_minutes: int, first_check_now: bool = True) -> None:
        """Run: a check now, then one per interval (GUI-15). The caller checks the guards."""
        self.state.running = True
        self.state.interval_minutes = interval_minutes
        self.state.last_block = None
        self._arm(0 if first_check_now else interval_minutes * 60)
        self.on_change()

    def stop(self) -> None:
        """Stop the checks. A check in progress finishes; no new one starts."""
        self.state.running = False
        self.state.next_check = None
        if self._task is not None and not self._task.done() and self.state.activity == "idle":
            self._task.cancel()
        self._task = None
        self.on_change()

    def shutdown(self) -> None:
        """Exit: stop the timer, keep the running flag (GUI-6)."""
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def _arm(self, seconds: float) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self.state.next_check = self.clock() + timedelta(seconds=seconds)
        self._task = asyncio.get_event_loop().create_task(self._wait_and_check(seconds))

    async def _wait_and_check(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.check()
        if self.state.running:
            self._arm(self.state.interval_minutes * 60)
            self.on_change()

    async def check(self) -> StepOutcome | None:
        """One check: the publish step as a subprocess. Skipped while an action runs."""
        if self.busy:
            return None
        self.state.activity = "publishing"
        self.on_change()
        try:
            result = await self.spawn([STEP, str(self.project_dir), "--json"], lambda pid: None)
        finally:
            self.state.activity = "idle"
        outcome = parse_step(result)
        self.apply(outcome, result)
        return outcome

    def apply(self, outcome: StepOutcome, result: ToolResult | None = None) -> None:
        """What a step result does (design §17.3)."""
        self.state.last_check = self.clock()
        self.state.last_result = outcome.describe()
        if result is not None:
            self.state.output = result.output[-200:]
        if outcome.result == "blocked":
            self.state.last_block = outcome.reason
        if outcome.stops:
            self.state.running = False
            self.state.next_check = None
        self.on_change()

    # --- actions ---------------------------------------------------------------------------

    def refuse_if_running(self) -> None:
        if self.state.running:
            raise ActionRefused(STOPPED_FIRST)

    def refuse_if_busy(self) -> None:
        if self.busy:
            raise ActionRefused(f"An action is running: {self.state.activity}")

    async def run_tool(
        self, module: str, args: Sequence[str], activity: str, stopped_only: bool = False
    ) -> ToolResult:
        """Run a command-line tool on this project under the project lock (GUI-25): the app
        takes the lock, names the subprocess in it, and removes it when the tool ends."""
        self.refuse_if_busy()
        if stopped_only:
            self.refuse_if_running()
        lock = self.lock_factory(self.project_dir)
        try:
            lock.acquire()
        except LockBusy as exc:
            raise ActionRefused(f"The project is busy (process {exc.process})") from None
        argv = [module, str(self.project_dir), *args]
        if self.verbose_once:
            argv.append("-v")
            self.verbose_once = False
        self.state.activity = activity
        self.on_change()
        try:
            result = await self.spawn(argv, lock.record_process)
        finally:
            lock.release()
            self.state.activity = "idle"
        self.state.output = result.output[-200:]
        self.state.last_result = f"{activity}: exit {result.code}: {result.last_line}"
        self.on_change()
        return result

    def in_process(self, activity: str, action: Callable[[], object]) -> object:
        """A write the app does itself (Reset failed entry, Reset anyway, Set origin), under
        the lock."""
        self.refuse_if_busy()
        lock = self.lock_factory(self.project_dir)
        try:
            lock.acquire()
        except LockBusy as exc:
            raise ActionRefused(f"The project is busy (process {exc.process})") from None
        try:
            return action()
        finally:
            lock.release()
            self.state.last_result = f"{activity}: done"
            self.on_change()

    def reset_failed_entry(self, entry_id: str) -> None:
        """GUI-18: set a permanently failed entry back to unpublished."""

        def act() -> None:
            ledger = self._ledger()
            ledger.clear_failure(entry_id)
            ledger.save()

        self.in_process("reset failed entry", act)
        self.state.last_block = None

    def reset_anyway(self) -> None:
        """GUI-19: reset the ledger although posts are still on the platform."""
        self.refuse_if_running()

        def act() -> None:
            ledger = self._ledger()
            ledger.reset()
            ledger.save()

        self.in_process("reset ledger", act)

    def set_origin(self, origin_text: str | None) -> None:
        """GUI-20: store publishing.origin (UTC text) with the comment-keeping save."""
        paths = resolve_project_paths(self.project_dir)
        self.in_process(
            "set origin",
            lambda: save_project(paths.project_config, {"publishing": {"origin": origin_text}}),
        )

    def _ledger(self) -> LedgerFile:
        paths = resolve_project_paths(self.project_dir)
        chronicle = load_yaml(paths.chronicle, Chronicle)
        return LedgerFile.load(paths.ledger, chronicle.story.id)
