"""The character form (GUI-21 to GUI-23): one per character, Save / Cancel; Add character opens
it empty. No Remove: a character is removed by a hand edit; Disable instead (MC-35)."""

from nicegui import ui

from microblogger.common.files import resolve_project_paths
from microblogger.common.project import load_project
from microblogger.common.source import read_source
from microblogger.gui import forms, status
from microblogger.gui.views.config_form import widget
from microblogger.gui.views.context import Manager
from microblogger.gui.views.dialogs import confirm


def render(manager: Manager, entry, index: int) -> None:
    paths = resolve_project_paths(entry.path)
    try:
        config = load_project(paths)
    except Exception as exc:  # noqa: BLE001
        ui.label(f"project.yaml cannot be edited in the form: {exc}").classes("text-red-8")
        return
    new = index >= len(config.characters)
    snap = status.load_snapshot(entry.path)
    with_entries = {e.character for e in snap.chronicle.entries} if snap.chronicle else set()
    before = (
        forms.empty_character(config) if new else forms.character_values(config.characters[index])
    )
    values = dict(before)
    helps = forms.help_texts()
    env = status.read_env(manager.repo / ".env")
    stamp = forms.file_stamp(paths.project_config)

    def changed() -> None:
        manager.dirty = values != before

    ui.label("Add character" if new else f"Character: {before['name']}").classes("text-xl")
    locked = not new and before["id"] in with_entries
    for f in forms.CHARACTER_FIELDS:
        widget(f, values, forms.help_for(helps, f"characters.{f.path}"), changed)
        if f.path == "id" and locked:
            ui.label("This character has entries: changing the id stops their publishing.").classes(
                "text-xs text-orange-8"
            )
        if f.kind == "env":
            ok = bool(env.get(values.get(f.path) or ""))
            ui.label("set" if ok else "missing").classes(
                "text-xs " + ("text-green-8" if ok else "text-red-8")
            )
        if f.path == "service_url":
            handle = env.get(values.get("handle_env") or "")
            url = forms.profile_url(values.get("service_url"), handle)
            if url:
                ui.link("Open the blog on Bluesky", url, new_tab=True).classes("text-sm").tooltip(
                    "Open this character's public page in a new tab, as any reader sees it"
                )
            else:
                ui.label(
                    "Blog link: set the handle in .env (Bluesky accounts on bsky.social only)."
                ).classes("text-xs text-grey-7")
        if f.path == "regenerate" and not new:

            async def regenerate() -> None:
                stored = (snap.chronicle.regenerated_labels() if snap.chronicle else {}).get(
                    before["id"]
                )
                label = forms.next_regenerate_label(values.get("regenerate"), stored)
                if await confirm(
                    f"Set the regenerate label to **{label}**? The next generation runs "
                    "regenerate this character part by part (costs money); its new entries "
                    "placed before the last published entry are held back."
                ):
                    values["regenerate"] = label
                    await save()

            ui.button("Regenerate character", on_click=regenerate).props("flat dense").tooltip(
                "After changing this character, have the AI write its posts again at the next "
                "generation (costs money)"
            )
    if config.story_mode == "SM":
        ui.label("SM mode: editing the account edits it for every character.").classes(
            "text-xs text-grey-7"
        )

    async def save() -> None:
        changes = forms.character_changes(config, index, before, values)
        if not changes:
            ui.notify("No change")
            return
        if forms.file_stamp(paths.project_config) != stamp and not await confirm(
            "project.yaml changed on disk since the form was opened. Overwrite those changes?"
        ):
            return
        try:
            saved = forms.save(paths.project_config, changes)
        except Exception as exc:  # noqa: BLE001
            ui.notify(
                f"Not saved: {exc}", type="negative", multi_line=True, timeout=0, close_button=True
            )
            return
        warnings = forms.change_warnings(config, saved, with_entries)
        if new or values.get("name") != before.get("name"):
            try:
                text = read_source(paths.root / saved.source.document_path)
                if not forms.name_in_source(values.get("name") or "", text):
                    warnings.append(f"The name '{values.get('name')}' is not found in the source.")
            except Exception:  # noqa: BLE001, S110 - no source yet: nothing to check
                pass
        for warning in warnings:
            ui.notify(warning, type="warning", timeout=10000)
        ui.notify("Saved", type="positive")
        manager.select(entry.path, "character", index)
        manager.refresh_tree()

    with ui.row():
        ui.button("Save", on_click=save).props("color=primary").tooltip(
            "Check and write the character to project.yaml; its comments are kept"
        )
        ui.button("Cancel", on_click=lambda: manager.select(entry.path, "character", index)).props(
            "flat"
        ).tooltip("Drop the changes and show the saved values again")
