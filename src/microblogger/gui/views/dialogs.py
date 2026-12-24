"""Dialogs: the page-level dialog factory, a plain question, one where the story id must be
typed, a choice and an output dialog."""

from nicegui import ui


def page_dialog() -> ui.dialog:
    """A dialog created in the page layout, outside the refreshed tree and view: the periodic
    refresh rebuilds those, which would delete a dialog opened from them. Removed once closed."""
    with ui.context.client.layout:
        created = ui.dialog()
    created.on("hide", created.delete)
    return created


async def confirm(text: str, ok: str = "OK") -> bool:
    with page_dialog() as dialog, ui.card().classes("max-w-xl"):
        ui.markdown(text)
        with ui.row():
            ui.button(ok, on_click=lambda: dialog.submit(True)).props("color=primary").tooltip(
                "Go ahead with the action described above"
            )
            ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat").tooltip(
                "Close without doing anything"
            )
    result = await dialog
    return bool(result)


async def typed_confirm(text: str, story_id: str, ok: str = "Confirm") -> bool:
    """The operator types the story id to confirm (GUI-16, GUI-19)."""
    with page_dialog() as dialog, ui.card().classes("max-w-xl"):
        ui.markdown(text)
        field = ui.input(f"Type the story id ({story_id}) to confirm")
        button = ui.button(ok, on_click=lambda: dialog.submit(field.value == story_id))
        button.props("color=negative")
        button.tooltip("Enabled once the story id is typed exactly; then runs the action")
        button.bind_enabled_from(field, "value", backward=lambda v: v == story_id)
        ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat").tooltip(
            "Close without doing anything"
        )
    return bool(await dialog)


async def choose(text: str, options: list[str]) -> str | None:
    with page_dialog() as dialog, ui.card().classes("max-w-xl"):
        ui.markdown(text)
        for option in options:
            ui.button(option, on_click=lambda o=option: dialog.submit(o)).props("flat")
    return await dialog


def show_output(title: str, lines: list[str]) -> None:
    with page_dialog() as dialog, ui.card().classes("w-[60rem] max-w-full"):
        ui.label(title).classes("text-lg")
        ui.code("\n".join(lines[-200:]) or "(no output)", language="text").classes("w-full")
        ui.button("Close", on_click=dialog.close).tooltip("Close this output")
    dialog.open()
