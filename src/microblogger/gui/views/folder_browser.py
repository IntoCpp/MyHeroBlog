"""Add project: the in-app folder browser, or a pasted path (GUI-4, design §17.1)."""

from pathlib import Path

from nicegui import ui

from microblogger.gui.folders import list_folder
from microblogger.gui.views.dialogs import page_dialog


async def pick_folder(start: Path) -> Path | None:
    current = {"path": Path(start)}
    with page_dialog() as dialog, ui.card().classes("w-[40rem] max-w-full"):
        ui.label("Add project: choose the project folder").classes("text-lg")
        path_input = ui.input("Folder (you can paste a path)", value=str(start)).classes("w-full")
        listing_area = ui.column().classes("w-full max-h-96 overflow-auto")

        def show(folder: Path) -> None:
            listing = list_folder(folder)
            current["path"] = listing.folder
            path_input.value = str(listing.folder)
            listing_area.clear()
            with listing_area:
                if listing.has_project:
                    ui.label("This folder has a project.yaml").classes("text-green-700")
                if listing.parent is not None:
                    ui.button("..", on_click=lambda: show(listing.parent)).props(
                        "flat dense"
                    ).tooltip("Go up to the parent folder")
                for sub in listing.subfolders:
                    marker = " (project)" if (sub / "project.yaml").is_file() else ""
                    ui.button(f"{sub.name}{marker}", on_click=lambda s=sub: show(s)).props(
                        "flat dense no-caps align=left"
                    ).tooltip("Open this folder")

        path_input.on("keydown.enter", lambda: show(Path(path_input.value)))
        show(Path(start))
        with ui.row():
            ui.button("Add this folder", on_click=lambda: dialog.submit(path_input.value)).tooltip(
                "Add the folder shown above; without a project.yaml you can create one from the "
                "template"
            )
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat").tooltip(
                "Close without adding a project"
            )
    result = await dialog
    return Path(result).expanduser() if result else None
