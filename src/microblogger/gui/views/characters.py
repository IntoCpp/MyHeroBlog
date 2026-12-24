"""The characters list: one card per character with its name, a short identity and whether it
is enabled; a click opens the character form. Add character at the end."""

from nicegui import ui

from microblogger.gui import forms, status
from microblogger.gui.views.context import Manager


def render(manager: Manager, entry) -> None:
    snap = status.load_snapshot(entry.path)
    ui.label("Characters").classes("text-xl")
    config = snap.config
    if config is None:
        ui.label(snap.config_error or "project.yaml cannot be read.").classes("text-red-8")
        return
    for index, character in enumerate(config.characters):
        card = ui.card().classes("w-full cursor-pointer").tight()
        card.on("click", lambda i=index: manager.select(entry.path, "character", i))
        card.tooltip("Open this character's settings to view or edit them")
        with card, ui.column().classes("p-3 gap-1"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("circle", color="green" if character.enabled else "grey", size="xs")
                ui.label(character.name).classes("text-lg")
                ui.label("Enabled" if character.enabled else "Disabled").classes(
                    "text-sm " + ("text-green-8" if character.enabled else "text-grey-7")
                )
            summary = forms.identity_summary(character.identity)
            ui.label(summary or "(no identity yet)").classes("text-sm text-grey-8")
    ui.button(
        "+ Add character",
        on_click=lambda: manager.select(entry.path, "character", len(config.characters)),
    ).props("flat").tooltip("Add a new character to this story, with an empty form")
