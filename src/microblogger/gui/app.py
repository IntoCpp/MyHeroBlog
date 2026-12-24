"""mb-gui: the Project Manager (requirements §16, design §17.1).

Starts NiceGUI's local server on 127.0.0.1 and opens a browser tab. One app per repository
folder: ongoing_blog/gui.lock names the running app's process and port; a second mb-gui opens a
tab on it and exits. Closing the tab does not stop the app; Exit or Ctrl+C does.
"""

import json
import os
import socket
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

from nicegui import app, ui

from microblogger.common.lock import boot_time, process_exists
from microblogger.gui.store import STATE_DIR
from microblogger.gui.views import (
    character_form,
    characters,
    chronicle,
    config_form,
    cost,
    logs,
    overview,
    tree,
)
from microblogger.gui.views.context import Manager
from microblogger.gui.views.dialogs import page_dialog
from microblogger.gui.views.folder_browser import pick_folder

APP_LOCK = STATE_DIR / "gui.lock"
DEFAULT_PORT = 8080
TITLE = "Micro Blogger - Project Manager"


# --- the page -------------------------------------------------------------------------------


def build_root(manager: Manager):
    """The page function given to ui.run (and to NiceGUI's test client)."""

    def root() -> None:
        ui.page_title(TITLE)

        @ui.refreshable
        def tree_pane() -> None:
            tree.render(manager)

        @ui.refreshable
        def view_pane() -> None:
            _view(manager)

        @ui.refreshable
        def running_label() -> None:
            ui.label(f"Running: {manager.running_count()}")

        def refresh_tree() -> None:
            tree_pane.refresh()
            running_label.refresh()

        client = ui.context.client
        manager.add_page(client.id, view_pane.refresh, refresh_tree)
        client.on_delete(lambda: manager.remove_page(client.id))

        with ui.header().classes("items-center"):
            ui.label(TITLE).classes("text-lg")
            ui.space()
            ui.button("+ Add project", on_click=lambda: add_project(manager)).props(
                "flat color=white"
            ).tooltip("Manage another story: choose its folder, or create a new project in one")
            running_label()
            ui.button("Settings", on_click=lambda: settings_dialog(manager)).props(
                "flat color=white"
            ).tooltip("Change the default check interval and how times are shown")
            ui.button("Exit", on_click=lambda: exit_app(manager)).props("flat color=white").tooltip(
                "Stop the app; running projects resume when you start it again"
            )
        with ui.splitter(value=25).classes("w-full h-[calc(100vh-5rem)]") as splitter:
            with splitter.before:
                tree_pane()
            with splitter.after, ui.column().classes("w-full p-4"):
                view_pane()

        def tick() -> None:
            # The status depends on the time and on files written by the tools: refresh the
            # tree, and the overview (never a form, which would lose the edits).
            refresh_tree()
            if manager.selection.view == "overview" and not manager.dirty:
                view_pane.refresh()

        ui.timer(10.0, tick)

    return root


def _view(manager: Manager) -> None:
    entry = manager.entry(manager.selection.path)
    if entry is None:
        ui.label("Select a project, or add one with + Add project.").classes("text-grey-7")
        return
    view = manager.selection.view
    if view == "config":
        config_form.render(manager, entry)
    elif view == "characters":
        characters.render(manager, entry)
    elif view == "character":
        character_form.render(manager, entry, manager.selection.index)
    elif view == "chronicle":
        chronicle.render(manager, entry)
    elif view == "cost":
        cost.render(manager, entry)
    elif view == "logs":
        logs.render(manager, entry)
    else:
        overview.render(manager, entry)


async def add_project(manager: Manager) -> None:
    folder = await pick_folder(
        Path.home() if not manager.state.projects else Path(manager.state.projects[-1].path).parent
    )
    if folder is None:
        return
    add_folder(manager, folder)


def add_folder(manager: Manager, folder: Path) -> bool:
    """Add a folder to the list (GUI-4); its status shows whether project.yaml is valid."""
    try:
        entry = manager.state.add(folder, Path(folder).resolve().name)
    except ValueError as exc:
        ui.notify(str(exc), type="warning")
        return False
    status = manager.status(entry)
    if status.config is not None:
        entry.name = status.config.story.title
    manager.save()
    manager.select(entry.path)
    manager.refresh_tree()
    return True


def settings_dialog(manager: Manager) -> None:
    settings = manager.state.settings
    with page_dialog() as dialog, ui.card():
        ui.label("Settings").classes("text-lg")
        interval = ui.number(
            "Default check interval (minutes)", value=settings.default_interval_minutes, min=1
        )
        interval.tooltip("The check interval given to a newly added project")
        utc = ui.checkbox("Show times in UTC", value=settings.show_utc)
        utc.tooltip("Show every time in UTC instead of your local time")

        def save() -> None:
            settings.default_interval_minutes = max(1, int(interval.value or 10))
            settings.show_utc = bool(utc.value)
            manager.save()
            dialog.close()
            manager.refresh()

        ui.button("Save", on_click=save).tooltip("Keep these settings and close")
    dialog.open()


def exit_app(manager: Manager) -> None:
    manager.shutdown()
    release_app_lock()
    app.shutdown()


# --- the app lock (GUI-1) -------------------------------------------------------------------


def running_app(path: Path = APP_LOCK) -> int | None:
    """The port of a live app of this repository folder, or None (stale or no lock)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        process, port = int(data["process"]), int(data["port"])
        taken = datetime.fromisoformat(data["taken_at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if process == os.getpid() or not process_exists(process):
        return None
    booted = boot_time()
    if booted is not None and taken < booted:
        return None
    return port


def take_app_lock(port: int, path: Path = APP_LOCK) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    data = {"process": os.getpid(), "port": port, "taken_at": datetime.now(UTC).isoformat()}
    Path(path).write_text(json.dumps(data), encoding="utf-8")


def release_app_lock(path: Path = APP_LOCK) -> None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if int(data.get("process", 0)) == os.getpid():
            Path(path).unlink()
    except (OSError, ValueError, TypeError):
        pass


def free_port(preferred: int = DEFAULT_PORT) -> int:
    for port in (preferred, 0):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return sock.getsockname()[1]
    raise OSError("no free port")


def main() -> None:
    port = running_app()
    if port is not None:
        url = f"http://127.0.0.1:{port}"
        print(f"The Project Manager already runs for this folder: {url}")
        webbrowser.open(url)
        return
    port = free_port()
    take_app_lock(port)
    manager = Manager(Path.cwd())
    app.on_startup(manager.resume)
    app.on_shutdown(manager.shutdown)
    app.on_shutdown(release_app_lock)
    print(f"Project Manager: http://127.0.0.1:{port}  (Ctrl+C or Exit to stop)")
    ui.run(
        build_root(manager),
        host="127.0.0.1",
        port=port,
        title=TITLE,
        reload=False,
        show=True,
        show_welcome_message=False,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
