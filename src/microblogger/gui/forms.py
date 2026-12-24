"""The mapping between the forms and project.yaml (requirements GUI-21 to GUI-23, design §17.6).

A form edits flat values keyed by a dotted path ("schedule.frequency", or for a character
"name"). form_values turns a ProjectConfig into those values; changes turns the edited values back
into the nested changes of the comment-keeping save (common/project_writer.py), with only the
changed keys, so the comments of the others stay in place. The help texts are the comments of
docs/project_template.yaml (design §18.10). No NiceGUI here: tested without a browser.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from microblogger.common.durations import format_duration
from microblogger.common.models import CharacterConfig, ProjectConfig
from microblogger.common.project_writer import save_project

TEMPLATE = Path(__file__).resolve().parents[3] / "docs" / "project_template.yaml"


@dataclass(frozen=True)
class Field:
    path: str
    label: str
    kind: str  # text, textarea, int, optional_int, bool, choice, duration, optional_duration,
    #            datetime, lines, hours, readonly, disabled, mode, language
    options: tuple[str, ...] = ()


# Sections of the configuration form, in order (design §17.6). schema_version is hidden.
SECTIONS: dict[str, list[Field]] = {
    "Story": [
        Field("story_mode", "Story mode", "mode", ("SS", "SM", "MM")),
        Field("story.id", "Story id", "text"),
        Field("story.title", "Title", "text"),
        Field("story.description", "Description", "textarea"),
    ],
    "Source": [
        Field("source.document_path", "Source document", "text"),
        Field("source.start_marker", "Start marker", "optional_textarea"),
    ],
    "Interactions": [
        Field("interaction_level", "Interaction level", "choice", ("low", "normal", "high")),
    ],
    "Schedule": [
        Field("schedule.timezone", "Time zone", "timezone"),
        Field("schedule.frequency", "Frequency (per character)", "optional_duration"),
        Field("schedule.max_posts_per_calendar_day", "Max posts per day", "optional_int"),
        Field("schedule.allowed_hours", "Allowed hours", "hours"),
    ],
    "Content": [
        Field("content.language", "Language", "language"),
        Field("content.writing_style", "Writing style", "textarea"),
        Field("content.guidelines", "Guidelines (one per line)", "lines"),
        Field("content.max_post_length", "Max post length", "int"),
        Field("content.link_buffer", "Link buffer", "int"),
    ],
    "Generation": [
        Field("generation.models.chapter_analysis", "Model: chapter analysis", "model"),
        Field("generation.models.story_planning", "Model: story planning", "model"),
        Field("generation.models.blog_generation", "Model: blog generation", "model"),
        Field("generation.models.interactions", "Model: interactions (MM)", "model"),
        Field("generation.allow_research", "Allow research (not available yet)", "disabled"),
        Field("generation.batch_source_chars", "Part size (characters)", "int"),
        Field("generation.batch_entries", "Posts per part", "int"),
    ],
    "Platform": [Field("platform", "Platform", "readonly")],
    "Publishing": [
        Field("publishing.origin", "Origin (UTC)", "datetime"),
        Field("publishing.dry_run", "Dry run", "bool"),
        Field("publishing.catch_up_after", "Catch up after", "duration"),
        Field("publishing.catch_up_spacing", "Catch-up spacing", "duration"),
        Field("auto_continue", "Auto-continue", "bool"),
        Field("continue_when_unpublished_below", "Continue when unpublished below", "int"),
        Field("verbose", "Verbose", "bool"),
    ],
}

CHARACTER_FIELDS: list[Field] = [
    Field("id", "Id", "text"),
    Field("name", "Name", "text"),
    Field("identity", "Identity", "textarea"),
    Field("perspective", "Perspective", "text"),
    Field("handle_env", "Handle variable", "env"),
    Field("app_password_env", "App password variable", "env"),
    Field("service_url", "Service URL", "text"),
    Field("knows_at_start", "Knows at start (id: relationship, one per line)", "knows"),
    Field("regenerate", "Regenerate label", "optional_text"),
    Field("enabled", "Enabled", "bool"),
]
ACCOUNT_KEYS = ("handle_env", "app_password_env", "service_url")
KNOWN_MODELS = ("gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-5", "gpt-5-mini")


# --- values ---------------------------------------------------------------------------------


def _get(data: Mapping[str, Any], path: str) -> Any:
    value: Any = data
    for key in path.split("."):
        value = value.get(key) if isinstance(value, Mapping) else None
    return value


def _to_form(kind: str, value: Any) -> Any:
    if kind in ("duration", "optional_duration"):
        return format_duration(value) if value is not None else ""
    if kind == "datetime":
        return value.isoformat().replace("+00:00", "Z") if value is not None else ""
    if kind == "lines":
        return "\n".join(value or [])
    if kind == "knows":
        return "\n".join(f"{k}: {v}" for k, v in (value or {}).items())
    if kind in (
        "text",
        "textarea",
        "optional_text",
        "optional_textarea",
        "timezone",
        "model",
        "env",
        "language",
    ):
        return "" if value is None else str(value)
    return value


def form_values(config: ProjectConfig) -> dict[str, Any]:
    """The configuration form's values (every section)."""
    data = config.model_dump()
    return {f.path: _to_form(f.kind, _get(data, f.path)) for fs in SECTIONS.values() for f in fs}


def character_values(character: CharacterConfig) -> dict[str, Any]:
    data = character.model_dump()
    return {f.path: _to_form(f.kind, data.get(f.path)) for f in CHARACTER_FIELDS}


def empty_character(config: ProjectConfig) -> dict[str, Any]:
    """The values of a new character (GUI-21). In SM mode the account fields are copied from the
    other characters."""
    values = {f.path: _to_form(f.kind, None) for f in CHARACTER_FIELDS}
    values.update(perspective="first_person", service_url="https://bsky.social", enabled=True)
    if config.story_mode == "SM" and config.characters:
        first = config.characters[0]
        values.update({key: getattr(first, key) for key in ACCOUNT_KEYS})
    return values


def _from_form(kind: str, value: Any) -> Any:
    """A form value as the value written to project.yaml. Invalid input is passed on as given,
    so the tools' check names the field."""
    if kind in ("optional_int",):
        return None if value in (None, "") else _int(value)
    if kind == "int":
        return _int(value)
    if kind in ("optional_duration", "datetime", "optional_text", "optional_textarea"):
        text = (value or "").strip() if isinstance(value, str) else value
        return text or None
    if kind == "lines":
        return [line.strip() for line in str(value or "").splitlines() if line.strip()]
    if kind == "knows":
        result = {}
        for line in str(value or "").splitlines():
            if ":" in line:
                key, relation = line.split(":", 1)
                if key.strip():
                    result[key.strip()] = relation.strip()
        return result
    if kind == "hours":
        return sorted(int(h) for h in value) if value else None
    return value


def _int(value: Any) -> Any:
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


def _nest(path: str, value: Any, into: dict[str, Any]) -> None:
    keys = path.split(".")
    node = into
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value


def changes(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """The nested changes of the configuration form: changed keys only."""
    result: dict[str, Any] = {}
    for fields in SECTIONS.values():
        for f in fields:
            if f.kind in ("readonly", "disabled"):
                continue
            if f.path in after and after[f.path] != before.get(f.path):
                _nest(f.path, _from_form(f.kind, after[f.path]), result)
    return result


def character_changes(
    config: ProjectConfig,
    index: int,
    before: Mapping[str, Any],
    after: Mapping[str, Any],
) -> dict[str, Any]:
    """The changes for character index (len(config.characters) appends a new one). In SM mode
    an account change is applied to every character (design §17.6)."""
    count = len(config.characters)
    if index >= count:
        item = {f.path: _from_form(f.kind, after.get(f.path)) for f in CHARACTER_FIELDS}
        item = {k: v for k, v in item.items() if v not in (None, "", {}) or k == "enabled"}
        return {"characters": [{}] * count + [item]}
    item = {
        f.path: _from_form(f.kind, after[f.path])
        for f in CHARACTER_FIELDS
        if f.path in after and after[f.path] != before.get(f.path)
    }
    items: list[dict[str, Any]] = [{} for _ in range(count)]
    items[index] = item
    if config.story_mode == "SM":
        account = {k: v for k, v in item.items() if k in ACCOUNT_KEYS}
        for other in range(count):
            if other != index:
                items[other] = dict(account)
    return {"characters": items} if item else {}


# --- warnings (GUI-23) ----------------------------------------------------------------------


def change_warnings(
    old: ProjectConfig,
    new: ProjectConfig,
    characters_with_entries: set[str] = frozenset(),
) -> list[str]:
    """Non-blocking warnings shown after a save."""
    warnings = []
    if old.story_mode != new.story_mode:
        warnings.append(
            "story_mode changed: the chronicle depends on it; regenerate from part 1 (MC-2)."
        )
    if old.generation.models != new.generation.models:
        warnings.append(
            "a model changed: generation stops until 'Allow mixed settings once' or "
            "'Regenerate from part N'."
        )
    if old.story.id != new.story.id:
        warnings.append("story.id changed: the chronicle and the ledger no longer match.")
    old_ids = old.character_ids
    new_ids = new.character_ids
    for position, old_id in enumerate(old_ids):
        if position < len(new_ids) and new_ids[position] != old_id:
            note = (
                " Its entries are no longer published." if old_id in characters_with_entries else ""
            )
            warnings.append(f"character id '{old_id}' changed to '{new_ids[position]}'.{note}")
    return warnings


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\u2018\u2019\u02bc`´]", "'", text)


def name_in_source(name: str, source_text: str) -> bool:
    """The name check (GUI-23): is the character's name in the source, case and apostrophe
    style ignored?"""
    return bool(name.strip()) and _normalize(name.strip()) in _normalize(source_text)


def next_regenerate_label(current: str | None, stored: str | None = None) -> str:
    """The next free vN label after the current one and the one stored in the chronicle."""
    numbers = [
        int(m.group(1))
        for label in (current, stored)
        if label and (m := re.fullmatch(r"v(\d+)", label.strip()))
    ]
    return f"v{max(numbers, default=0) + 1}"


def save(project_file: Path, form_changes: Mapping[str, Any]) -> ProjectConfig:
    """Save through the comment-keeping save (validated first; nothing written on error)."""
    return save_project(project_file, form_changes)


def file_stamp(path: Path) -> float | None:
    """The modification time, to warn when the file changed on disk while a form was open."""
    path = Path(path)
    return path.stat().st_mtime if path.is_file() else None


def origin_text(moment: datetime) -> str:
    """A time as stored in publishing.origin: UTC, ISO 8601 with Z."""
    return moment.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# --- help texts (design §18.10) -------------------------------------------------------------


def help_texts(template: Path = TEMPLATE) -> dict[str, str]:
    """The help text of each field: the comment lines directly above its key followed by the
    comment at the end of its line. Keys are dotted paths; character fields are keyed
    "characters.<key>". Read with ruamel.yaml for the key positions."""
    try:
        text = Path(template).read_text(encoding="utf-8").replace("\r\n", "\n")
    except OSError:
        return {}
    lines = text.split("\n")
    data = YAML().load(text)
    result: dict[str, str] = {}
    _collect(data, "", lines, result)
    return result


def _collect(node: Any, prefix: str, lines: list[str], result: dict[str, str]) -> None:
    if isinstance(node, CommentedSeq):
        if node and isinstance(node[0], CommentedMap):
            _collect(node[0], prefix, lines, result)
        return
    if not isinstance(node, CommentedMap):
        return
    for key in node:
        line_no, _ = node.lc.key(key)
        path = f"{prefix}{key}"
        result[path] = _comment_for(lines, line_no)
        _collect(node[key], f"{path}.", lines, result)


def _comment_for(lines: list[str], line_no: int) -> str:
    above = []
    index = line_no - 1
    while index >= 0 and lines[index].strip().startswith("#"):
        above.append(lines[index].strip().lstrip("#").strip())
        index -= 1
    parts = list(reversed(above))
    line = lines[line_no]
    if " #" in line and not line.strip().startswith("#"):
        parts.append(line.split(" #", 1)[1].strip())
    return " ".join(parts)


def help_for(helps: Mapping[str, str], path: str) -> str:
    """The help text of a field, or of the nearest parent key that has one (the stage models
    share the comment of generation.models)."""
    while path:
        if helps.get(path):
            return helps[path]
        path = path.rpartition(".")[0]
    return ""


# --- characters list and profile link -------------------------------------------------------

BLUESKY_SERVICE = "bsky.social"
BLUESKY_PROFILE = "https://bsky.app/profile/"


def identity_summary(identity: str, max_chars: int = 240) -> str:
    """The identity shortened for the characters list (about 1 to 3 lines): whitespace folded,
    cut at a word with an ellipsis."""
    text = " ".join((identity or "").split())
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0]
    return cut + "..."


def profile_url(service_url: str | None, handle: str | None) -> str | None:
    """The public web page of a Bluesky account (no login needed), or None when the handle is
    not set or the account is on another server (its web page is not known)."""
    handle = (handle or "").strip().lstrip("@")
    if not handle or BLUESKY_SERVICE not in (service_url or ""):
        return None
    return BLUESKY_PROFILE + handle


def option_bullets(help_text: str, options) -> str:
    """Markdown of a help text with one bullet per option definition ("SS: ...", "SM: ..."):
    the text before the first definition stays a paragraph."""
    pattern = r"\b(" + "|".join(re.escape(o) for o in options) + r"):"
    parts = re.split(pattern, help_text or "")
    if len(parts) < 3:
        return help_text or ""
    lines = [parts[0].strip()] if parts[0].strip() else []
    lines.append("")
    for option, text in zip(parts[1::2], parts[2::2], strict=False):
        lines.append(f"- **{option}**: {text.strip()}")
    return "\n".join(lines).strip()
