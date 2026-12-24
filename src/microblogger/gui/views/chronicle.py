"""The chronicle view (GUI-17, GUI-31): a read-only table of the entries, filtered by character
and status; held-back, missed and not-publishable entries are marked. "Try another origin"
recomputes the Due column for a chosen origin; nothing is written."""

from datetime import datetime

from nicegui import ui

from microblogger.blogger.scheduler import (
    due_time,
    effective_origin,
    held_back,
    is_missed,
)
from microblogger.blogger.selection import publishable
from microblogger.common.clock import utc_now
from microblogger.gui import status
from microblogger.gui.views.context import Manager, open_in_os


def rows(snap: status.Snapshot, time, origin: datetime | None = None) -> list[dict]:
    """The table rows. origin: a chosen origin for the Due column, else publishing.origin; the
    due times include the ledger's time adjustment, as the Blogger computes them."""
    chronicle, ledger, config = snap.chronicle, snap.ledger, snap.config
    if chronicle is None or ledger is None or config is None:
        return []
    allowed = publishable(chronicle, config.enabled_only())
    allowed_ids = {e.entry_id for e in allowed}
    held = {e.entry_id for e in held_back(allowed, ledger)}
    origin = origin or config.publishing.origin
    start = effective_origin(origin, ledger.time_adjustment) if origin else None
    now = utc_now()
    result = []
    for entry in chronicle.entries:
        state = ledger.get(entry.entry_id)
        due = due_time(start, entry) if start else None
        marks = []
        if entry.entry_id not in allowed_ids:
            marks.append("not publishable")
        elif entry.entry_id in held:
            marks.append("held back")
        elif (
            state.status != "published"
            and due
            and is_missed(due, now, config.publishing.catch_up_after)
        ):
            marks.append("missed")
        result.append(
            {
                "entry": entry.entry_id,
                "character": entry.character,
                "kind": entry.kind,
                "target": entry.target or entry.target_character or "",
                "text": entry.text or "",
                "due": time(due),
                "status": state.status + (" (deleted)" if state.deleted_at else ""),
                "published": time(state.published_at) if state.published_at else "",
                "error": state.last_error or "",
                "mark": ", ".join(marks),
            }
        )
    return result


def render(manager: Manager, entry) -> None:
    snap = status.load_snapshot(entry.path)
    with ui.row().classes("items-center"):
        ui.label("Chronicle").classes("text-xl")
        if snap.paths is not None:
            ui.button("Open chronicle", on_click=lambda: open_in_os(snap.paths.chronicle)).props(
                "flat dense"
            ).tooltip("Open chronicle.yaml in your editor, to read every field of the entries")
    if snap.chronicle is None:
        ui.label(snap.chronicle_error or "No chronicle yet.")
        return
    data = rows(snap, manager.time)
    fields = [
        "entry",
        "character",
        "kind",
        "target",
        "text",
        "due",
        "status",
        "published",
        "error",
        "mark",
    ]
    columns = [{"name": f, "label": f.capitalize(), "field": f, "align": "left"} for f in fields]
    characters = ["(all)"] + sorted({r["character"] for r in data})
    statuses = ["(all)", "unpublished", "published", "failed"]
    with ui.row().classes("items-center"):
        who = ui.select(characters, value="(all)", label="Character").classes("w-40")
        who.tooltip("Show only the entries of one character")
        what = ui.select(statuses, value="(all)", label="Status").classes("w-40")
        what.tooltip("Show only unpublished, published or failed entries")
        trial = ui.input("Try another origin (local time, YYYY-MM-DD HH:MM)").classes("w-80")
        trial.tooltip(
            "See when each entry would be due if the story started at this time, before you "
            "use Set origin. Nothing is saved; empty: the current origin"
        )
    table = ui.table(columns=columns, rows=data, row_key="entry", pagination=50).classes("w-full")

    def recompute() -> None:
        nonlocal data
        text = (trial.value or "").strip()
        origin = None
        if text:
            try:
                origin = datetime.fromisoformat(text).astimezone()
            except ValueError:
                ui.notify("Invalid time: use YYYY-MM-DD HH:MM", type="warning")
                return
        data = rows(snap, manager.time, origin)
        apply()

    trial.on("keydown.enter", recompute)
    trial.on("blur", recompute)

    def apply() -> None:
        table.rows = [
            r
            for r in data
            if who.value in ("(all)", r["character"])
            and (what.value == "(all)" or r["status"].startswith(what.value))
        ]
        table.update()

    who.on_value_change(apply)
    what.on_value_change(apply)
