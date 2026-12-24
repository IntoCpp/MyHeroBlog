"""The project overview and its actions (requirements GUI-8 to GUI-20, GUI-26)."""

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from nicegui import ui

from microblogger.common.clock import utc_now
from microblogger.gui import forms, logs, status
from microblogger.gui.runner import BLOGGER, GENERATOR, ProjectRunner
from microblogger.gui.store import ProjectEntry, testconn_result
from microblogger.gui.views import restart_wizard
from microblogger.gui.views.context import Manager, guarded, open_in_os
from microblogger.gui.views.dialogs import (
    choose,
    confirm,
    page_dialog,
    show_output,
    typed_confirm,
)

CONVERT_SCRIPT = Path("scripts") / "convert_revision3.py"


def _row(label: str, value: str) -> None:
    with ui.row().classes("w-full no-wrap gap-2"):
        ui.label(label).classes("w-36 shrink-0 text-grey-7")
        ui.label(value).classes("whitespace-pre-wrap")


def run_guard(project_status: status.ProjectStatus) -> str | None:
    """Why Run or Publish now is refused (GUI-15), or None."""
    config = project_status.config
    if config is None:
        return project_status.reason
    if config.publishing.dry_run:
        return "Run is not offered in a dry run"
    if config.publishing.origin is None:
        return "Set the origin first"
    if project_status.missing_credentials:
        return "Missing " + ", ".join(project_status.missing_credentials)
    return None


def render(manager: Manager, entry: ProjectEntry) -> None:
    runner = manager.runner(entry)
    snap = status.load_snapshot(entry.path)
    st = manager.status(entry, snapshot=snap)
    config = st.config
    root = Path(entry.path)

    async def tool(module: str, args: list[str], activity: str, stopped: bool = False):
        result = await guarded(lambda: runner.run_tool(module, args, activity, stopped))
        manager.refresh()
        return result

    with ui.row().classes("w-full items-center"):
        ui.label((config.story.title if config else entry.name).upper()).classes("text-xl")
        ui.space()
        if runner.busy:
            ui.spinner(size="sm")
            ui.label(runner.state.activity)
        ui.icon("circle", color=st.colour)
        ui.label(st.state).classes("text-lg")
    ui.label(st.reason).classes("text-grey-8")
    with ui.row().classes("items-center"):
        ui.label(f"Folder: {entry.path}")
        ui.button("Open folder", on_click=lambda: open_in_os(root)).props("flat dense").tooltip(
            "Open the project folder in the file manager, to see or edit its files"
        )
        ui.button("Open .env", on_click=lambda: open_in_os(manager.repo / ".env")).props(
            "flat dense"
        ).tooltip("Edit the account handles, app passwords and the OpenAI key (kept out of git)")
        more = ui.button(icon="more_vert").props("flat dense")
        more.tooltip("More project actions")
        with more, ui.menu():

            async def remove() -> None:
                if await confirm(f"Remove **{entry.name}** from the list? No file is deleted."):
                    try:
                        manager.state.remove(entry.path)
                    except ValueError as exc:
                        ui.notify(str(exc), type="warning")
                        return
                    manager.runners.pop(entry.path, None)
                    manager.save()
                    manager.select(None)
                    manager.refresh_tree()

            ui.menu_item("Remove from list", on_click=remove).tooltip(
                "Stop managing this project here; its folder and files are kept"
            )

    if config is None:
        _offers(manager, entry, runner, st, tool)
        return

    _run_section(manager, entry, runner, st, snap, tool)
    ui.separator()
    _details(manager, entry, st, snap)


def _offers(manager, entry, runner, st, tool) -> None:
    root = Path(entry.path)
    if st.offer == status.OFFER_CREATE:

        def create() -> None:
            target = root / "project.yaml"
            if target.exists():  # never over an existing file (GUI-33)
                ui.notify("project.yaml already exists", type="warning")
                return
            shutil.copyfile(forms.TEMPLATE, target)
            ui.notify("project.yaml created from the template; fill in the forms")
            manager.refresh()
            manager.refresh_tree()

        ui.button("Create project.yaml from template", on_click=create).tooltip(
            "Start a new project in this folder: copies a commented project.yaml to fill in"
        )
    elif st.offer == status.OFFER_CONVERT:

        async def convert() -> None:
            script = str(manager.repo / CONVERT_SCRIPT)
            result = await guarded(
                lambda: runner.run_tool(script, [], "converting (preview)", True)
            )
            if result is None:
                return
            show_output("Conversion preview", result.output)
            if result.code == 0 and await confirm("Write the converted files (after a backup)?"):
                result = await tool(script, ["--write"], "converting", True)
                if result is not None:
                    show_output("Conversion", result.output)
            manager.refresh_tree()

        ui.button("Convert from revision 3", on_click=convert).tooltip(
            "This project uses the old file format: shows the conversion, then writes it after "
            "a backup"
        )


def _run_section(manager, entry, runner: ProjectRunner, st, snap, tool) -> None:
    config = st.config
    _row(
        "Mode",
        f"{config.story_mode}   Platform: {config.platform}   "
        f"Dry run: {'on' if config.publishing.dry_run else 'off'}",
    )
    with ui.row().classes("items-center"):
        interval = ui.number("Check every (min)", value=entry.interval_minutes, min=1, step=1)
        interval.classes("w-40")
        interval.tooltip("How often a running project checks whether a post is due")

        def set_interval(value) -> None:
            if value and int(value) >= 1:
                entry.interval_minutes = int(value)
                runner.state.interval_minutes = int(value)
                manager.save()

        interval.on_value_change(lambda e: set_interval(e.value))
        if st.suggested_interval:
            ui.label(f"suggested {st.suggested_interval}")
            ui.button(
                "Use suggested",
                on_click=lambda: (set_interval(st.suggested_interval), manager.refresh()),
            ).props("flat dense").tooltip(
                "Use the interval that fits the spacing of the posts and the catch-up limit"
            )
        ui.label(
            f"last check {manager.time(runner.state.last_check)}; "
            f"next {manager.time(runner.state.next_check)}"
        )
    if st.interval_too_long:
        ui.label(
            "The check interval is longer than catch_up_after: entries on time would be treated "
            "as missed."
        ).classes("text-orange-8")
    if runner.state.last_result:
        _row("Last result", runner.state.last_result)

    guard = run_guard(st)
    with ui.row():
        if runner.state.running:
            ui.button("Stop", on_click=lambda: (runner.stop(), manager.refresh())).props(
                "color=negative"
            ).tooltip("Stop the checks; nothing is posted until you press Run again")
        elif not config.publishing.dry_run:

            def run() -> None:
                if guard:
                    ui.notify(guard, type="warning")
                    return
                runner.start(entry.interval_minutes)
                manager.refresh()

            ui.button("Run", on_click=run).props("color=positive").tooltip(
                "Start publishing: the app checks on the interval and posts each entry when due"
            )

        async def publish_now() -> None:
            if guard:
                ui.notify(guard, type="warning")
                return
            await tool(BLOGGER, [], "publishing")

        ui.button("Publish now", on_click=publish_now).tooltip(
            "Run one check now instead of waiting for the next one: posts what is due"
        )

        async def testconn() -> None:
            result = await tool(BLOGGER, ["--testconn"], "testing the connection")
            if result is None:
                return
            entry.last_testconn = testconn_result(utc_now(), result.code == 0, result.last_line)
            manager.save()
            show_output("Test connection", result.output)
            manager.refresh()

        ui.button("Test connection", on_click=testconn).tooltip(
            "Log in to every account of the story without posting, to check the credentials"
        )
        verbose = ui.checkbox("Verbose for one run", value=runner.verbose_once)
        verbose.tooltip("Write detailed log lines during the next action only, to find a problem")
        verbose.on_value_change(lambda e: setattr(runner, "verbose_once", e.value))

    with ui.row():

        async def generate(args: list[str], text: str, stopped: bool = False) -> None:
            if not await confirm(text + "\n\nGeneration calls the AI and **costs money**."):
                return
            result = await tool(GENERATOR, args, "generating a part", stopped)
            if result is not None and result.code != 0:
                show_output("Generation failed", result.output)

        gen = ui.button(
            "Generate next part",
            on_click=lambda: generate([], "Generate the next part of the story?"),
        )
        if st.story_complete:
            gen.disable()
            gen.tooltip("The story is complete")
        else:
            gen.tooltip("Ask the AI to write the posts of the next part of the book (costs money)")
        if st.generation_blocked:
            ui.button(
                "Allow mixed settings once",
                on_click=lambda: generate(
                    ["--allow-mixed-settings"],
                    "Generate the next part with the changed settings:\n\n- "
                    + "\n- ".join(st.generation_blocked),
                ),
            ).tooltip(
                "Generation stopped because settings changed since the last part: generate this "
                "one part with the new settings anyway"
            )

        async def redo() -> None:
            if runner.state.running:
                ui.notify("Stop the project first", type="warning")
                return
            with page_dialog() as dialog, ui.card():
                ui.label("Regenerate from part N")
                number = ui.number("Part", value=max(st.parts, 1), min=1, max=max(st.parts, 1))
                ui.label(
                    "The parts from N on are generated again (the AI costs money). Entries "
                    "already published stay published; new entries placed before the last "
                    "published entry are held back."
                ).classes("text-sm")
                ui.button(
                    "Regenerate", on_click=lambda: dialog.submit(int(number.value or 1))
                ).tooltip("Generate the parts from N on again (costs money)")
                ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat").tooltip(
                    "Close without generating"
                )
            part = await dialog
            if part:
                result = await tool(GENERATOR, ["--redo-from", str(part)], "generating", True)
                if result is not None and result.code != 0:
                    show_output("Regeneration failed", result.output)

        ui.button("Regenerate from part N", on_click=redo).tooltip(
            "Write the posts again from a given part, for example after changing a character "
            "or the style (costs money)"
        )
        ui.button(
            "Restart story...", on_click=lambda: restart_wizard.open_wizard(manager, entry, st)
        ).tooltip(
            "Start the story over: delete its posts, reset the ledger, set a new origin, step by "
            "step"
        )

    with ui.row():

        async def delete_posts() -> None:
            await delete_story_posts(manager, entry, runner, st, tool)

        ui.button("Delete story posts", on_click=delete_posts).props(
            "outline color=negative"
        ).tooltip("Remove every post of this story from the accounts; asks for the story id")

        async def reset_ledger() -> None:
            await reset_with_path(manager, entry, runner, st, tool)

        ui.button("Reset ledger", on_click=reset_ledger).props("outline color=negative").tooltip(
            "Mark every entry unpublished, to publish the story again; delete the posts first"
        )
        ui.button("Set origin", on_click=lambda: set_origin_dialog(manager, runner, st)).tooltip(
            "Choose when the story starts; every post is due at its time after this moment"
        )
        if st.permanent_failure and st.next is not None:

            async def reset_failed() -> None:
                if await confirm(
                    f"Set entry {st.next.entry_id} back to unpublished? Fix the cause first."
                ):
                    await guarded(lambda: runner.reset_failed_entry(st.next.entry_id))
                    manager.refresh()

            ui.button("Reset failed entry", on_click=reset_failed).props("color=warning").tooltip(
                "After fixing the cause, let the blocked entry be published again"
            )


async def delete_story_posts(manager, entry, runner, st, tool) -> bool:
    config = st.config
    if config.publishing.dry_run:
        ui.notify("Refused in a dry run", type="warning")
        return False
    if runner.state.running:
        ui.notify("Stop the project first", type="warning")
        return False
    text = (
        "**Delete story posts.** Deletes every post of the story's accounts (and in MM mode "
        "their likes, reposts and follows of each other) and marks them deleted in the ledger. "
        "The chronicle, the ledger file and the accounts are kept. Bluesky limits deletions "
        "per day; a deletion stopped by the limit can be continued the next day."
    )
    if not await typed_confirm(text, config.story.id, "Delete"):
        return False
    result = await tool(BLOGGER, ["--delete-posts", "--yes"], "deleting", True)
    if result is not None:
        show_output("Delete story posts", result.output)
    return result is not None and result.code == 0


async def reset_with_path(manager, entry, runner, st, tool) -> bool:
    """Reset ledger with the reset path of GUI-19 while posts are still on the platform."""
    if runner.state.running:
        ui.notify("Stop the project first", type="warning")
        return False
    remaining = st.published - st.deleted
    if remaining <= 0:
        if not await confirm("Reset the ledger? Every entry becomes unpublished."):
            return False
        result = await tool(BLOGGER, ["--reset-ledger", "--yes"], "resetting", True)
        if result is not None and result.code != 0:
            show_output("Reset ledger", result.output)
        return result is not None and result.code == 0
    delete = "Delete the posts, then reset (recommended)"
    anyway = "Reset anyway"
    choice = await choose(
        f"{remaining} post(s) are still on the platform; the reset is refused until they are "
        "deleted.",
        [delete, anyway, "Stop here"],
    )
    if choice == delete:
        if await delete_story_posts(manager, entry, runner, manager.status(entry), tool):
            result = await tool(BLOGGER, ["--reset-ledger", "--yes"], "resetting", True)
            return result is not None and result.code == 0
        return False
    if choice == anyway:
        text = (
            "**Reset anyway.** The posts left on the platform stay there, and the story is "
            "published again next to them."
        )
        if await typed_confirm(text, st.config.story.id, "Reset"):
            await guarded(runner.reset_anyway)
            manager.refresh()
            return True
    return False


async def set_origin_dialog(manager: Manager, runner: ProjectRunner, st) -> None:
    """GUI-20: a date-time in local time with Now and Now + 1 h; stored as UTC."""
    current = st.config.publishing.origin
    local = (current or datetime.now(UTC)).astimezone()
    with page_dialog() as dialog, ui.card():
        ui.label("Set origin (local time)")
        date = ui.date_input("Date", value=local.strftime("%Y-%m-%d"))
        time = ui.time_input("Time", value=local.strftime("%H:%M"))

        def preset(delta: timedelta) -> None:
            moment = datetime.now().astimezone() + delta
            date.value = moment.strftime("%Y-%m-%d")
            time.value = moment.strftime("%H:%M")

        with ui.row():
            ui.button("Now", on_click=lambda: preset(timedelta(0))).props("flat").tooltip(
                "Fill in the current time: the first posts are due right away"
            )
            ui.button("Now + 1 h", on_click=lambda: preset(timedelta(hours=1))).props(
                "flat"
            ).tooltip("Fill in one hour from now, to leave time for a last check")
        with ui.row():
            ui.button("Set", on_click=lambda: dialog.submit(f"{date.value} {time.value}")).tooltip(
                "Save this date and time as the story's origin"
            )
            ui.button("Clear", on_click=lambda: dialog.submit("")).props("flat").tooltip(
                "Remove the origin: nothing can be published until a new one is set"
            )
            ui.button("Cancel", on_click=lambda: dialog.submit(None)).props("flat").tooltip(
                "Close without changing the origin"
            )
    value = await dialog
    if value is None:
        return
    text = None
    if value:
        try:
            moment = datetime.strptime(value, "%Y-%m-%d %H:%M").astimezone()
        except ValueError:
            ui.notify("invalid date or time", type="warning")
            return
        text = forms.origin_text(moment)
    await guarded(lambda: runner.set_origin(text))
    manager.refresh()


def _details(manager: Manager, entry: ProjectEntry, st, snap) -> None:
    config = st.config
    t = manager.time
    _row("Story", f"{config.story.title}  (id {config.story.id})")
    if config.story.description:
        _row("Description", config.story.description)
    origin = config.publishing.origin
    _row("Origin", f"{t(origin)}  ({status.format_time(origin, True)})" if origin else "not set")
    _row(
        "Auto-continue",
        f"{'on' if config.auto_continue else 'off'} (below "
        f"{config.continue_when_unpublished_below})   Verbose: "
        f"{'on' if config.verbose else 'off'}",
    )
    if st.next is not None:
        _row(
            "Next post",
            f"{st.next.entry_id} {st.next.character} {st.next.kind}  "
            f'{t(st.next.time)}\n"{st.next.text}"',
        )
    if st.last is not None:
        _row(
            "Last post",
            f"{st.last.entry_id} {st.last.character} {st.last.kind}  "
            f'{t(st.last.time)}\n"{st.last.text}"',
        )
    _row(
        "Published",
        f"{st.published} of {st.publishable} publishable ({st.total} in total); failed "
        f"{st.failed_transient} transient, {st.failed_permanent} permanent; held back "
        f"{st.held_back}; not publishable {st.not_publishable}; deleted {st.deleted}",
    )
    with ui.row().classes("w-full no-wrap gap-2 items-center"):
        ui.label("Schedule").classes("w-36 shrink-0 text-grey-7")
        if st.missed:
            ui.label(f"{st.missed} missed, catch-up ~{t(st.catch_up_end)}")
            runner = manager.runner(entry)

            async def shift() -> None:
                if await confirm(
                    "Shift the story: move the rest of the story later by the time missed, "
                    "instead of catching up the missed entries one by one. Nothing is posted."
                ):
                    result = await guarded(
                        lambda: runner.run_tool(BLOGGER, ["--shift-missed"], "shifting", True)
                    )
                    if result is not None and result.code != 0:
                        show_output("Shift the story", result.output)
                    manager.refresh()

            ui.button("Shift the story", on_click=shift).props("flat dense").tooltip(
                "Move the rest of the story later instead of posting the missed entries one "
                "after the other"
            )
        else:
            ui.label("on time")
        if st.time_shift:
            ui.label(f"fixed shift {st.time_shift}")
        if st.story_end:
            ui.label(f"last publishable entry due {t(st.story_end)}")
    book = f"part {st.parts}"
    if st.source_percent is not None:
        book += f", {st.source_percent}% of the source"
    if st.story_complete:
        book += ", story complete"
    _row("Book", book)
    if st.regenerations:
        _row("Regenerations", "\n".join(st.regenerations))
    if st.generation_blocked:
        _row("Generation", "blocked: " + "; ".join(st.generation_blocked))
    with ui.row().classes("w-full no-wrap gap-2 items-center"):
        ui.label("Generation").classes("w-36 shrink-0 text-grey-7")
        ui.label(f"{st.parts} part(s), {st.tokens:,} tokens")
        ui.button("Cost details", on_click=lambda: manager.select(entry.path, "cost")).props(
            "flat dense"
        ).tooltip("See the tokens and the estimated price per AI model")
    rows = []
    for row in st.characters:
        state = "enabled" if row.enabled else "disabled"
        nxt = f"{row.next} {t(row.next_due)}" if row.next else "-"
        rows.append(
            f"{row.name} ({state}): last {row.last or '-'} / next {nxt}; published "
            f"{row.published}, to publish {row.remaining}"
        )
    _row("Characters", "\n".join(rows))
    creds = [f"{name}: {'set' if ok else 'missing'}" for name, ok in st.credentials.items()]
    creds.append(f"OPENAI_API_KEY: {'set' if st.openai_key_set else 'missing'}")
    test = entry.last_testconn
    if test is not None:
        creds.append(
            f"last connection test {t(test.at)}: {'OK' if test.ok else 'failed'} {test.summary}"
        )
    _row("Credentials", "\n".join(creds))
    count = logs.count_new_problems(entry.path, entry.acknowledged)
    with ui.row().classes("w-full no-wrap gap-2 items-center"):
        ui.label("Problems").classes("w-36 shrink-0 text-grey-7")
        ui.label(f"{count} new warning(s)" if count else "none")
        if count:
            ui.button("Show", on_click=lambda: manager.select(entry.path, "logs")).props(
                "flat dense"
            ).tooltip("Open the logs to read the new warnings and errors")

            def acknowledge() -> None:
                entry.acknowledged.update(logs.acknowledge_all(Path(entry.path)))
                manager.save()
                manager.refresh()
                manager.refresh_tree()

            ui.button("Acknowledge all", on_click=acknowledge).props("flat dense").tooltip(
                "Mark the warnings as read without opening the logs; clears the badge"
            )
