"""The logs view (GUI-29, GUI-30): a tab per log file, levels coloured, filters, following the
live log while a run is active, Open in OS, Rotate log. Opening it acknowledges the new lines
(GUI-28)."""

from pathlib import Path

from nicegui import ui

from microblogger.gui import logs
from microblogger.gui.views.context import Manager, guarded, open_in_os

COLOURS = {"WARNING": "text-orange-8", "ERROR": "text-red-8", "CRITICAL": "text-red-10"}


def render(manager: Manager, entry) -> None:
    root = Path(entry.path)
    runner = manager.runner(entry)
    files = logs.log_files(root)
    before = dict(entry.acknowledged)
    entry.acknowledged.update(logs.acknowledge_all(root))  # opening the logs clears the badge
    manager.save()
    manager.refresh_tree()
    ui.label("Logs").classes("text-xl")
    if not files:
        ui.label("No log yet.")
        return
    mode = ui.toggle(["all", "warnings and errors", "new"], value="all")
    mode.tooltip("All lines, only the problems, or only the problems since you last looked")
    with ui.tabs() as tabs:
        for path in files:
            ui.tab(path.name)
    with ui.tab_panels(tabs, value=files[0].name).classes("w-full"):
        for path in files:
            with ui.tab_panel(path.name):
                with ui.row():
                    ui.button("Open in OS", on_click=lambda p=path: open_in_os(p)).props(
                        "flat"
                    ).tooltip("Open the whole log file in your editor, to search or copy it")
                    if path.name in logs.LOG_NAMES:

                        def rotate(name=path.name) -> None:
                            if runner.state.running or runner.busy:
                                ui.notify("Stop the project first", type="warning")
                                return
                            entry.acknowledged = logs.rotate(root, name, entry.acknowledged)
                            manager.save()
                            manager.refresh()

                        ui.button("Rotate log", on_click=lambda r=rotate: guarded(r)).props(
                            "flat"
                        ).tooltip("Start a new empty log; the current one is kept as .1")
                area = ui.column().classes("w-full font-mono text-xs gap-0")
                _fill(area, path, mode.value, before.get(path.name, 0))
                mode.on_value_change(
                    lambda e, a=area, p=path: _fill(a, p, e.value, before.get(p.name, 0))
                )
                if path.name in logs.LOG_NAMES:
                    ui.timer(
                        3.0,
                        lambda a=area, p=path: (
                            runner.busy and _fill(a, p, mode.value, before.get(p.name, 0))
                        ),
                    )


def _fill(area, path: Path, mode: str, acknowledged: int) -> None:
    if mode == "new":
        lines = [line for line in logs.read_lines(path, acknowledged) if line.is_problem]
    else:
        lines = logs.tail(path)
        if mode == "warnings and errors":
            lines = [line for line in lines if line.is_problem]
    area.clear()
    with area:
        groups = logs.group_repeats(lines) if mode != "all" else [(line, 1) for line in lines]
        for line, count in groups[-2000:]:
            text = line.text + (f"   (x{count})" if count > 1 else "")
            ui.label(text).classes(COLOURS.get(line.level, "") + " whitespace-pre-wrap")
