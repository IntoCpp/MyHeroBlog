"""Restart story (GUI-19): delete the story posts, reset the ledger, optionally regenerate from
part 1, set a new origin. Steps are checkboxes with progress; a failed step offers retry or Stop
here (and Reset anyway for the reset step); steps already done are not run again."""

from nicegui import ui

from microblogger.gui.runner import BLOGGER, GENERATOR
from microblogger.gui.views.context import Manager, guarded
from microblogger.gui.views.dialogs import choose, page_dialog, show_output, typed_confirm

STEPS = [
    ("delete", "Delete story posts"),
    ("reset", "Reset the ledger"),
    ("regenerate", "Regenerate from part 1 (costs money)"),
    ("origin", "Set a new origin"),
]


def open_wizard(manager: Manager, entry, st) -> None:
    runner = manager.runner(entry)
    if runner.state.running:
        ui.notify("Stop the project first", type="warning")
        return
    config = st.config
    done: set[str] = set()
    with page_dialog() as dialog, ui.card().classes("w-[40rem] max-w-full"):
        ui.label("Restart story").classes("text-lg")
        ui.label(
            "Leaves no story post on the platform and the project files ready for a re-run."
        ).classes("text-sm")
        boxes = {}
        marks = {}
        for key, label in STEPS:
            with ui.row().classes("items-center"):
                boxes[key] = ui.checkbox(label, value=key != "regenerate")
                boxes[key].tooltip("Untick to skip this step")
                marks[key] = ui.icon("radio_button_unchecked")
        if config.publishing.dry_run:
            boxes["delete"].value = False
            boxes["delete"].disable()
            boxes["delete"].tooltip("Not in a dry run")

        async def run_step(key: str) -> bool:
            if key == "delete":
                result = await guarded(
                    lambda: runner.run_tool(BLOGGER, ["--delete-posts", "--yes"], "deleting", True)
                )
            elif key == "reset":
                result = await guarded(
                    lambda: runner.run_tool(BLOGGER, ["--reset-ledger", "--yes"], "resetting", True)
                )
            elif key == "regenerate":
                result = await guarded(
                    lambda: runner.run_tool(GENERATOR, ["--redo-from", "1"], "generating", True)
                )
            else:
                from microblogger.gui.views.overview import set_origin_dialog

                await set_origin_dialog(manager, runner, manager.status(entry))
                return True
            if result is None:
                return False
            if result.code != 0:
                show_output(f"{key} failed", result.output)
            return result.code == 0

        async def start() -> None:
            needs_confirm = boxes["delete"].value and "delete" not in done
            if needs_confirm and not await typed_confirm(
                "Restart story: the story's posts are deleted from the platform.",
                config.story.id,
            ):
                return
            for key, _ in STEPS:
                if not boxes[key].value or key in done:
                    continue
                marks[key].name = "hourglass_top"
                while True:
                    if await run_step(key):
                        done.add(key)
                        marks[key].name = "check_circle"
                        break
                    options = ["Retry", "Stop here"]
                    if key == "reset":
                        options.insert(1, "Reset anyway")
                    choice = await choose(f"Step '{key}' failed. What now?", options)
                    if choice == "Reset anyway":
                        if await typed_confirm(
                            "Reset anyway: posts left on the platform stay there.",
                            config.story.id,
                        ):
                            await guarded(runner.reset_anyway)
                            done.add(key)
                            marks[key].name = "check_circle"
                            break
                    elif choice != "Retry":
                        marks[key].name = "error"
                        manager.refresh()
                        return
            ui.notify("Restart finished")
            manager.refresh()

        with ui.row():
            ui.button("Start", on_click=start).tooltip(
                "Run the ticked steps in order; steps already done are skipped"
            )
            ui.button("Close", on_click=dialog.close).props("flat").tooltip(
                "Close; the steps already done stay done"
            )
    dialog.open()
