"""The shared state of the page: the saved app state, one runner per project, the selection,
and the helpers every view uses (status, notifications, opening files)."""

import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from nicegui import ui

from microblogger.common.clock import utc_now
from microblogger.gui import logs, status
from microblogger.gui.runner import ActionRefused, ProjectRunner, subprocess_spawn
from microblogger.gui.store import STATE_FILE, AppState, ProjectEntry, load_state, save_state


@dataclass
class Selection:
    path: str | None = None
    view: str = "overview"  # overview, config, characters, character, chronicle, cost, logs
    index: int = 0  # the character index (len(characters) = Add character)


class Manager:
    def __init__(self, repo: Path, state_path: Path = STATE_FILE, spawn_factory=None) -> None:
        self.repo = Path(repo)
        self.state_path = state_path
        self.state: AppState = load_state(state_path)
        self.runners: dict[str, ProjectRunner] = {}
        self.selection = Selection()
        self.dirty = False  # a form has unsaved changes
        # One (view, tree) refresh pair per open page: the app survives the browser, so a
        # reload or a second tab adds a page; each refresh reaches every open page.
        self.pages: dict[str, tuple[Callable[[], None], Callable[[], None]]] = {}
        self._spawn_factory = spawn_factory or (lambda: subprocess_spawn(self.repo))

    def add_page(self, key: str, view: Callable[[], None], tree: Callable[[], None]) -> None:
        self.pages[key] = (view, tree)

    def remove_page(self, key: str) -> None:
        self.pages.pop(key, None)

    def refresh(self) -> None:
        for view, _ in list(self.pages.values()):
            view()

    def refresh_tree(self) -> None:
        for _, tree in list(self.pages.values()):
            tree()

    # --- projects --------------------------------------------------------------------------

    def entry(self, path: str | None) -> ProjectEntry | None:
        return self.state.find(path) if path else None

    def runner(self, entry: ProjectEntry) -> ProjectRunner:
        runner = self.runners.get(entry.path)
        if runner is None:
            runner = ProjectRunner(entry.path, self._spawn_factory(), on_change=self._changed)
            runner.state.running = False
            runner.state.interval_minutes = entry.interval_minutes
            self.runners[entry.path] = runner
        return runner

    def _changed(self) -> None:
        for entry in self.state.projects:
            runner = self.runners.get(entry.path)
            if runner is not None:
                entry.running = runner.state.running
        self.save()
        self.refresh_tree()

    def save(self) -> None:
        save_state(self.state, self.state_path)

    def resume(self) -> None:
        """At start: every project whose running flag is set resumes its checks (GUI-6)."""
        for entry in self.state.projects:
            if entry.running:
                self.runner(entry).start(entry.interval_minutes)

    def shutdown(self) -> None:
        for runner in self.runners.values():
            runner.shutdown()

    def status(self, entry: ProjectEntry, snapshot=None) -> status.ProjectStatus:
        runner = self.runner(entry)
        root = Path(entry.path)
        return status.project_status(
            root,
            utc_now(),
            running=runner.state.running,
            interval_minutes=entry.interval_minutes,
            new_warnings=logs.count_new_problems(root, entry.acknowledged),
            last_block=runner.state.last_block,
            env=status.read_env(self.repo / ".env"),
            snapshot=snapshot,
        )

    def running_count(self) -> int:
        return sum(1 for runner in self.runners.values() if runner.state.running)

    def select(self, path: str | None, view: str = "overview", index: int = 0) -> None:
        self.selection = Selection(path, view, index)
        self.dirty = False
        self.refresh()
        self.refresh_tree()  # the tree marks the new selection

    def time(self, moment) -> str:
        return status.format_time(moment, self.state.settings.show_utc)


async def guarded(action: Callable[[], Awaitable[object] | object]) -> object:
    """Run an action; a refusal or a project error is shown as a notification."""
    try:
        result = action()
        if hasattr(result, "__await__"):
            result = await result
        return result
    except ActionRefused as exc:
        ui.notify(str(exc), type="warning")
    except Exception as exc:  # noqa: BLE001 - shown to the operator, never raised into NiceGUI
        ui.notify(str(exc).splitlines()[0] if str(exc) else type(exc).__name__, type="negative")
    return None


def open_in_os(path: Path) -> None:
    """Open a folder or file with the OS (design §17.1)."""
    path = Path(path)
    if not path.exists():
        ui.notify(f"not found: {path}", type="warning")
        return
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])  # noqa: S603, S607
    else:
        subprocess.Popen(["xdg-open", str(path)])  # noqa: S603, S607
