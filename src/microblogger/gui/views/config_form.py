"""The configuration form (GUI-21 to GUI-23, design §17.6): one tab per section, Save / Cancel,
the help texts of the template, validation by the tools' own check, change warnings."""

from pathlib import Path
from zoneinfo import available_timezones

from nicegui import ui

from microblogger.common.files import resolve_project_paths
from microblogger.common.project import load_project
from microblogger.gui import forms
from microblogger.gui.views.context import Manager
from microblogger.gui.views.dialogs import confirm


def widget(f: forms.Field, values: dict, help_text: str, on_change) -> None:
    """One field's widget, bound to values[f.path]."""
    value = values.get(f.path)

    def set_(v) -> None:
        values[f.path] = v
        on_change()

    with ui.column().classes("w-full gap-0"):
        if f.kind == "mode":
            ui.label(f.label)
            ui.toggle(list(f.options), value=value, on_change=lambda e: set_(e.value))
            ui.markdown(forms.option_bullets(help_text, f.options)).classes("text-xs text-grey-7")
            return
        elif f.kind in ("choice",):
            ui.select(
                list(f.options), label=f.label, value=value, on_change=lambda e: set_(e.value)
            ).classes("w-60")
        elif f.kind == "timezone":
            ui.select(
                sorted(available_timezones()),
                label=f.label,
                value=value,
                with_input=True,
                on_change=lambda e: set_(e.value),
            ).classes("w-80")
        elif f.kind == "model":
            options = sorted(set(forms.KNOWN_MODELS) | {value})
            ui.select(
                options,
                label=f.label,
                value=value,
                with_input=True,
                new_value_mode="add-unique",
                on_change=lambda e: set_(e.value),
            ).classes("w-80")
        elif f.kind == "language":
            same = value == "source"
            choice = ui.radio(
                {"source": "same as the source text", "code": "language code"},
                value="source" if same else "code",
            ).props("inline")
            code = ui.input("Language code", value="" if same else value).classes("w-40")
            code.bind_visibility_from(choice, "value", value="code")
            choice.on_value_change(lambda e: set_("source" if e.value == "source" else code.value))
            code.on_value_change(lambda e: choice.value == "code" and set_(e.value))
        elif f.kind in ("bool", "disabled"):
            box = ui.checkbox(f.label, value=bool(value), on_change=lambda e: set_(e.value))
            if f.kind == "disabled":
                box.disable()
        elif f.kind == "readonly":
            ui.input(f.label, value=str(value)).props("readonly").classes("w-60")
        elif f.kind in ("int", "optional_int"):
            ui.number(
                f.label,
                value=value,
                step=1,
                on_change=lambda e: set_(None if e.value is None else int(e.value)),
            ).classes("w-60")
        elif f.kind == "hours":
            ui.label(f.label)
            ui.select(
                list(range(24)),
                value=value or [],
                multiple=True,
                on_change=lambda e: set_(e.value or None),
            ).props("use-chips").classes("w-full")
        elif f.kind in ("textarea", "optional_textarea", "lines", "knows"):
            ui.textarea(f.label, value=value, on_change=lambda e: set_(e.value)).classes("w-full")
        else:
            ui.input(f.label, value=value, on_change=lambda e: set_(e.value)).classes("w-full")
        if help_text:
            ui.label(help_text).classes("text-xs text-grey-7")


def render(manager: Manager, entry) -> None:
    paths = resolve_project_paths(entry.path)
    try:
        config = load_project(paths)
    except Exception as exc:  # noqa: BLE001
        ui.label(f"project.yaml cannot be edited in the form: {exc}").classes("text-red-8")
        return
    helps = forms.help_texts()
    before = forms.form_values(config)
    values = dict(before)
    stamp = forms.file_stamp(paths.project_config)

    def changed() -> None:
        manager.dirty = values != before

    ui.label("Configuration").classes("text-xl")
    names = list(forms.SECTIONS)
    with ui.tabs() as tabs:
        for name in names:
            ui.tab(name)
    with ui.tab_panels(tabs, value=names[0]).classes("w-full"):
        for name, fields in forms.SECTIONS.items():
            with ui.tab_panel(name):
                for f in fields:
                    widget(f, values, forms.help_for(helps, f.path), changed)
                if name == "Source":
                    _source_preview(Path(entry.path), values)

    async def save() -> None:
        changes = forms.changes(before, values)
        if not changes:
            ui.notify("No change")
            return
        if forms.file_stamp(paths.project_config) != stamp and not await confirm(
            "project.yaml changed on disk since the form was opened. Overwrite those changes?"
        ):
            return
        try:
            new = forms.save(paths.project_config, changes)
        except Exception as exc:  # noqa: BLE001 - the message names the field
            ui.notify(
                f"Not saved: {exc}", type="negative", multi_line=True, timeout=0, close_button=True
            )
            return
        for warning in forms.change_warnings(config, new):
            ui.notify(warning, type="warning", timeout=10000)
        ui.notify("Saved", type="positive")
        manager.select(entry.path, "config")
        manager.refresh_tree()

    with ui.row():
        ui.button("Save", on_click=save).props("color=primary").tooltip(
            "Check and write the changes to project.yaml; its comments are kept"
        )
        ui.button("Cancel", on_click=lambda: manager.select(entry.path, "config")).props(
            "flat"
        ).tooltip("Drop the changes and show the saved values again")


def _source_preview(root: Path, values: dict) -> None:
    """The first lines of the story after the start marker."""
    from microblogger.common.source import read_source

    area = ui.label().classes("text-xs whitespace-pre-wrap font-mono")

    def show() -> None:
        try:
            text = read_source(root / values["source.document_path"])
        except Exception as exc:  # noqa: BLE001
            area.text = f"(source not readable: {exc})"
            return
        marker = values.get("source.start_marker") or ""
        if marker:
            index = text.find(marker)
            if index < 0:
                area.text = "(the start marker is not found in the source)"
                return
            text = text[index:]
        area.text = "\n".join(text.strip().splitlines()[:8])

    ui.button("Preview the start of the story", on_click=show).props("flat dense").tooltip(
        "Check that the start marker finds the right place in the book"
    )
