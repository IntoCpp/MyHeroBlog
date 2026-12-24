"""The status of a project and every value of its overview (requirements GUI-8 to GUI-13,
GUI-27; design §17.4).

Everything is computed from the project's files with the tools' own functions; nothing is stored
twice. Pure apart from reading files: the current time, the environment and the app's own facts
(running, new warnings, the last blocked step) are passed in.
"""

import contextlib
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dotenv import dotenv_values

from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import (
    catch_up_end,
    due_time,
    effective_origin,
    held_back,
    missed_entries,
    next_entry,
)
from microblogger.blogger.selection import publishable
from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import ProjectPaths, load_yaml, resolve_project_paths
from microblogger.common.models import (
    Chronicle,
    ChronicleEntry,
    GenerationProgress,
    ProjectConfig,
    UsageFile,
)
from microblogger.common.project import OLD_FORMAT_HINT, load_project, missing_credentials
from microblogger.generator.pipeline import generation_blockers

# States, in the order of precedence (design §17.4).
BLOCKED = "Blocked"
DRY_RUN = "Dry run"
COMPLETE = "Complete"
WARNINGS = "Running with new warnings"
RUNNING = "Running"
READY = "Ready"

STATE_COLOURS = {
    BLOCKED: "red",
    DRY_RUN: "grey",
    COMPLETE: "teal",
    WARNINGS: "amber",
    RUNNING: "blue",
    READY: "green",
}

OFFER_CREATE = "create"  # no project.yaml: offer "Create project.yaml from template"
OFFER_CONVERT = "convert"  # a revision-3 project.yaml: offer "Convert from revision 3"
OPENAI_KEY = "OPENAI_API_KEY"


def read_env(env_file: Path = Path(".env")) -> dict[str, str]:
    """The variables the tools would see: .env, with the process environment winning (§10).
    Read again on each call, so an edit of .env shows at once; the app never loads it into its
    own environment (design §17.1)."""
    values = {k: v for k, v in dotenv_values(env_file).items() if v is not None}
    values.update(os.environ)
    return values


def format_time(moment: datetime | None, show_utc: bool = False, tz=None) -> str:
    """A time for display: local time (or tz), or UTC on demand (GUI-7)."""
    if moment is None:
        return "-"
    if show_utc:
        return moment.astimezone(UTC).strftime("%a %d %b %H:%M UTC")
    return moment.astimezone(tz).strftime("%a %d %b %H:%M")


@dataclass
class Snapshot:
    """The project's files, read once. Each part is None when missing or invalid; the error
    says why."""

    root: Path
    paths: ProjectPaths | None = None
    config: ProjectConfig | None = None
    config_error: str | None = None
    offer: str | None = None
    chronicle: Chronicle | None = None
    chronicle_error: str | None = None
    ledger: LedgerFile | None = None
    ledger_error: str | None = None
    progress: GenerationProgress | None = None
    usage: UsageFile | None = None


def load_snapshot(project_dir: str | Path) -> Snapshot:
    snap = Snapshot(root=Path(project_dir))
    try:
        snap.paths = resolve_project_paths(project_dir)
    except MicroBloggerError as exc:
        snap.config_error = str(exc)
        return snap
    paths = snap.paths
    if not paths.project_config.is_file():
        snap.config_error = "project.yaml not found"
        snap.offer = OFFER_CREATE
    else:
        try:
            snap.config = load_project(paths)
        except MicroBloggerError as exc:
            snap.config_error = str(exc)
            if OLD_FORMAT_HINT in str(exc):
                snap.offer = OFFER_CONVERT
    if paths.chronicle.is_file():
        try:
            snap.chronicle = load_yaml(paths.chronicle, Chronicle)
        except MicroBloggerError as exc:
            snap.chronicle_error = str(exc)
    if snap.chronicle is not None:
        try:
            snap.ledger = LedgerFile.load_or_create(paths.ledger, snap.chronicle.story.id)
        except MicroBloggerError as exc:
            snap.ledger_error = str(exc)
    for attr, path, model in (
        ("progress", paths.progress, GenerationProgress),
        ("usage", paths.usage, UsageFile),
    ):
        if path.is_file():
            with contextlib.suppress(MicroBloggerError):
                setattr(snap, attr, load_yaml(path, model))
    return snap


@dataclass
class EntryView:
    entry_id: str
    character: str
    kind: str
    text: str
    time: datetime | None  # due time (next) or published time (last)


@dataclass
class CharacterRow:
    id: str
    name: str
    enabled: bool
    missing: list[str]
    last: str | None = None
    next: str | None = None
    next_due: datetime | None = None
    published: int = 0
    remaining: int = 0


@dataclass
class ProjectStatus:
    state: str
    reason: str
    root: Path
    config: ProjectConfig | None = None
    offer: str | None = None
    next: EntryView | None = None
    last: EntryView | None = None
    total: int = 0
    publishable: int = 0
    published: int = 0
    failed_transient: int = 0
    failed_permanent: int = 0
    held_back: int = 0
    not_publishable: int = 0
    deleted: int = 0
    characters: list[CharacterRow] = field(default_factory=list)
    missed: int = 0
    catch_up_end: datetime | None = None
    time_shift: timedelta = timedelta(0)
    story_end: datetime | None = None
    parts: int = 0
    source_percent: int | None = None
    story_complete: bool = False
    regenerations: list[str] = field(default_factory=list)
    generation_blocked: list[str] = field(default_factory=list)
    tokens: int = 0
    credentials: dict[str, bool] = field(default_factory=dict)  # variable name -> set
    openai_key_set: bool = False
    suggested_interval: int | None = None
    interval_too_long: bool = False
    permanent_failure: bool = False

    @property
    def colour(self) -> str:
        return STATE_COLOURS[self.state]

    @property
    def missing_credentials(self) -> list[str]:
        return [name for name, ok in self.credentials.items() if not ok]


def suggested_interval(chronicle: Chronicle | None, config: ProjectConfig | None) -> int | None:
    """The chronicle's suggestion (SG-28), limited to catch_up_after when shown (design §18.4)."""
    if chronicle is None:
        return None
    value = chronicle.suggested_check_interval()
    if value is None:
        return None
    if config is not None:
        limit = int(config.publishing.catch_up_after.total_seconds() // 60)
        value = min(value, max(limit, 1))
    return value


def project_status(
    project_dir: str | Path,
    now: datetime,
    *,
    running: bool = False,
    interval_minutes: int = 10,
    new_warnings: int = 0,
    last_block: str | None = None,
    env: Mapping[str, str] | None = None,
    snapshot: Snapshot | None = None,
    tz=None,
) -> ProjectStatus:
    """The state (§17.4) with its reason, and the overview values. last_block is the reason of
    the app's last "blocked" step, for causes the files do not show."""
    snap = snapshot or load_snapshot(project_dir)
    env = {} if env is None else env
    status = ProjectStatus(state=READY, reason="", root=snap.root, offer=snap.offer)
    if snap.config is None:
        status.state, status.reason = BLOCKED, snap.config_error or "project.yaml is invalid"
        return status
    config = snap.config
    status.config = config
    enabled = config.enabled_only()
    _credentials(status, config, env)
    _generation(status, snap, config)
    status.suggested_interval = suggested_interval(snap.chronicle, config)
    catch_up_after = config.publishing.catch_up_after
    status.interval_too_long = timedelta(minutes=interval_minutes) > catch_up_after
    entries: list[ChronicleEntry] = []
    nxt: ChronicleEntry | None = None
    if snap.chronicle is not None and snap.ledger is not None:
        entries = publishable(snap.chronicle, enabled)
        nxt = _entries(status, snap, enabled, entries, now, interval_minutes)

    blocked = _blocked_reason(status, snap, config, nxt, running, last_block)
    if blocked:
        status.state, status.reason = BLOCKED, blocked
    elif config.publishing.dry_run:
        status.state, status.reason = DRY_RUN, "publishing.dry_run is on; nothing is posted"
    elif entries and nxt is None and status.story_complete:
        status.state, status.reason = COMPLETE, "every entry is published; the story is complete"
    elif running:
        status.state = WARNINGS if new_warnings else RUNNING
        status.reason = _running_reason(status, tz)
        if new_warnings:
            status.reason += f"; {new_warnings} new warning(s)"
    else:
        status.state = READY
        if nxt is None:
            status.reason = "all entries published; generate the next part"
        else:
            status.reason = _running_reason(status, tz)
    return status


def _running_reason(status: ProjectStatus, tz) -> str:
    if status.missed:
        return f"catching up ({status.missed} missed)"
    if status.next is not None and status.next.time is not None:
        return f"next post {format_time(status.next.time, tz=tz)}"
    return "no origin set" if status.next is not None else "nothing left to publish"


def _blocked_reason(
    status: ProjectStatus,
    snap: Snapshot,
    config: ProjectConfig,
    nxt: ChronicleEntry | None,
    running: bool,
    last_block: str | None,
) -> str | None:
    source = snap.root / config.source.document_path
    if not source.is_file():
        return f"source file not found: {config.source.document_path}"
    if snap.chronicle_error:
        return snap.chronicle_error.splitlines()[0]
    if snap.ledger_error:
        return snap.ledger_error.splitlines()[0]
    if status.permanent_failure and nxt is not None and snap.ledger is not None:
        error = snap.ledger.get(nxt.entry_id).last_error
        return f"entry {nxt.entry_id} failed permanently ({error}); fix the cause, then reset it"
    if status.generation_blocked and snap.chronicle is not None and nxt is None:
        return "generation blocked: " + "; ".join(status.generation_blocked)
    if last_block:
        return last_block
    if not running and not config.publishing.dry_run:
        if snap.chronicle is None:
            return "no chronicle yet: generate the first part"
        if config.publishing.origin is None:
            return "no origin set: set publishing.origin to run"
        if status.missing_credentials:
            return "missing " + ", ".join(status.missing_credentials)
    return None


def _credentials(status: ProjectStatus, config: ProjectConfig, env: Mapping[str, str]) -> None:
    missing = set(missing_credentials(config.enabled_only(), env))
    for character in config.enabled_characters:
        for name in (character.handle_env, character.app_password_env):
            status.credentials[name] = name not in missing
    status.openai_key_set = bool(env.get(OPENAI_KEY))


def _generation(status: ProjectStatus, snap: Snapshot, config: ProjectConfig) -> None:
    progress = snap.progress
    if progress is not None:
        status.parts = len(progress.parts)
        status.story_complete = progress.complete
        if progress.source_length:
            status.source_percent = math.floor(
                100 * progress.source_offset / progress.source_length
            )
        status.regenerations = [
            f"{r.character} ({r.label}) next part {r.next_part}" for r in progress.regenerations
        ]
    try:
        status.generation_blocked = generation_blockers(progress, snap.chronicle, config)
    except Exception:  # noqa: BLE001 - a status must never fail on a hand-edited file
        status.generation_blocked = []
    if snap.usage is not None:
        status.tokens = sum(r.input_tokens + r.output_tokens for r in snap.usage.records)


def _entries(
    status: ProjectStatus,
    snap: Snapshot,
    config: ProjectConfig,
    entries: list[ChronicleEntry],
    now: datetime,
    interval_minutes: int,
) -> ChronicleEntry | None:
    chronicle, ledger = snap.chronicle, snap.ledger
    assert chronicle is not None and ledger is not None
    status.total = len(chronicle.entries)
    status.publishable = len(entries)
    status.not_publishable = status.total - status.publishable
    status.time_shift = ledger.time_adjustment
    for entry in chronicle.entries:
        state = ledger.get(entry.entry_id)
        if state.status == "published":
            status.published += 1
        elif state.status == "failed":
            if state.error_permanent:
                status.failed_permanent += 1
            else:
                status.failed_transient += 1
        if state.deleted_at is not None:
            status.deleted += 1
    status.held_back = len(held_back(entries, ledger))
    nxt = next_entry(entries, ledger)
    origin = config.publishing.origin
    start = effective_origin(origin, ledger.time_adjustment) if origin is not None else None

    def due(entry: ChronicleEntry) -> datetime | None:
        return due_time(start, entry) if start is not None else None

    if nxt is not None:
        status.next = _view(chronicle, nxt, due(nxt))
        status.permanent_failure = (
            ledger.get(nxt.entry_id).status == "failed" and ledger.get(nxt.entry_id).error_permanent
        )
    published = [
        (ledger.get(e.entry_id).published_at, e)
        for e in chronicle.entries
        if ledger.get(e.entry_id).status == "published"
    ]
    if published:
        when, entry = max(published, key=lambda item: (item[0] is not None, item[0]))
        status.last = _view(chronicle, entry, when)
    if entries and start is not None:
        status.story_end = due(entries[-1])
        missed = missed_entries(entries, ledger, start, now, config.publishing.catch_up_after)
        status.missed = len(missed)
        status.catch_up_end = catch_up_end(
            now,
            status.missed,
            config.publishing.catch_up_spacing,
            timedelta(minutes=interval_minutes),
        )
    _character_rows(status, snap, entries, nxt, due)
    return nxt


def _view(chronicle: Chronicle, entry: ChronicleEntry, when: datetime | None) -> EntryView:
    return EntryView(
        entry.entry_id,
        chronicle.character_name(entry.character),
        entry.kind,
        entry.text or (entry.target or entry.target_character or ""),
        when,
    )


def _character_rows(status, snap: Snapshot, entries, nxt, due) -> None:
    config, ledger = snap.config, snap.ledger
    rows = {}
    for character in config.characters:
        missing = [
            name
            for name in (character.handle_env, character.app_password_env)
            if not status.credentials.get(name, True)
        ]
        rows[character.id] = CharacterRow(character.id, character.name, character.enabled, missing)
    after_next = False
    for entry in entries:
        row = rows.get(entry.character)
        if row is None:
            continue
        if entry is nxt:
            after_next = True
        if ledger.get(entry.entry_id).status == "published":
            row.published += 1
            row.last = entry.entry_id
        else:
            row.remaining += 1
            if after_next and row.next is None:
                row.next = entry.entry_id
                row.next_due = due(entry)
    status.characters = list(rows.values())
