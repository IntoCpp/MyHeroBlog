"""Build the Story Chronicle data from project.yaml and the stage output (design §5.7, §16.2).

project.yaml supplies the story identity, the story mode, the characters and the content limits,
so the AI output cannot change them.

A story is built in parts (one part per mb-generate run). A part's posts and reactions arrive as
Drafts: offsets relative to the start of the part, and part-local references (p-1 for a post,
i-1 for a reaction from stage 4, a-... for one added by code). merge_part appends a part: it
sorts the drafts by offset (posts first at the same offset), gives them the next free entry ids,
turns the part-local targets into these ids, and moves the offsets after the last entry, one
frequency step later.

replace_character_in_part does the same for the regeneration of one character (design §16.4): it
removes that character's entries in the part's offset range, and the reactions that involve
them, and inserts the new drafts among the others.

The chronicle also records its last part (generator.last_part: its number and its offset_base),
which the pipeline compares with generation-progress.yaml at start (crash check, design §9).
"""

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from microblogger.common.durations import format_duration
from microblogger.common.models import Chronicle, ChronicleEntry, ProjectConfig

_ID_NUMBER = re.compile(r"^e-(\d+)$")
_PART_NOTE = re.compile(r"^part (\d+):")
MIN_STEP = timedelta(minutes=1)  # gap before a new part when the schedule has no frequency


@dataclass(frozen=True)
class Draft:
    """A post or reaction of a part, before it becomes a chronicle entry."""

    ref: str
    character: str
    kind: str
    offset: timedelta
    text: str | None = None
    target: str | None = None  # a part-local ref, or the entry id of an existing entry
    target_character: str | None = None
    in_story_time: str | None = None
    notes: str | None = None


def sort_drafts(drafts: list[Draft]) -> list[Draft]:
    """By offset; at the same offset, posts before reactions (MC-19); then in the given order."""
    return sorted(drafts, key=lambda d: (d.offset, d.kind != "post"))


def part_base(existing: Chronicle | None, config: ProjectConfig) -> timedelta:
    """Offset of a new part: after the last entry, one frequency step later."""
    if existing is None:
        return timedelta(0)
    step = config.schedule.frequency or MIN_STEP
    return max(entry.publish_after for entry in existing.entries) + max(step, MIN_STEP)


def _entries(
    drafts: list[Draft], base: timedelta, first_number: int, end: timedelta | None
) -> list[ChronicleEntry]:
    """Chronicle entries for drafts, with new ids from first_number and absolute offsets."""
    ordered = sort_drafts(drafts)
    ids = {draft.ref: f"e-{first_number + index:04d}" for index, draft in enumerate(ordered)}
    entries = []
    for draft in ordered:
        offset = base + draft.offset
        if end is not None:
            offset = min(offset, end - timedelta(seconds=1))
        entries.append(
            ChronicleEntry(
                entry_id=ids[draft.ref],
                character=draft.character,
                kind=draft.kind,  # type: ignore[arg-type]
                publish_after=max(offset, base),
                text=draft.text,
                target=ids.get(draft.target, draft.target) if draft.target else None,
                target_character=draft.target_character,
                in_story_time=draft.in_story_time,
                notes=draft.notes,
            )
        )
    return entries


def _characters(existing: Chronicle | None, config: ProjectConfig) -> list[dict[str, str]]:
    """The chronicle's characters: the current ones (names from project.yaml), then the earlier
    ones that still have entries."""
    result = [{"id": c.id, "name": c.name} for c in config.characters]
    listed = set(config.character_ids)
    for character in existing.characters if existing else []:
        if character.id not in listed:
            result.append({"id": character.id, "name": character.name})
    return result


def _generator(existing: Chronicle | None, note: str | None, last_part: dict | None,
               labels: dict[str, str] | None = None) -> dict[str, Any]:
    previous = dict(existing.generator or {}) if existing else {}
    notes = previous.get("notes", "")
    if note:
        notes = f"{notes}\n{note}".strip() if notes else note
    generator: dict[str, Any] = {}
    if notes:
        generator["notes"] = notes
    if last_part is not None:
        generator["last_part"] = last_part
    elif previous.get("last_part") is not None:
        generator["last_part"] = previous["last_part"]
    merged = dict(previous.get("regenerated") or {})
    merged.update(labels or {})
    if merged:
        generator["regenerated"] = merged
    return generator


def _chronicle_data(
    existing: Chronicle | None,
    config: ProjectConfig,
    entries: list[ChronicleEntry],
    generated_at: datetime,
    generator: dict[str, Any],
) -> dict[str, Any]:
    if entries and entries[0].publish_after != timedelta(0):
        # The first entry is time zero (SG-7). After a regeneration of part 1 the earliest entry
        # may start later; it is moved to 0s (nothing comes before it).
        entries = [entries[0].model_copy(update={"publish_after": timedelta(0)}), *entries[1:]]
    generator = {**generator, "suggested_check_interval": suggested_check_interval(entries)}
    return {
        "schema_version": 2,
        "story": {"id": config.story.id, "title": config.story.title},
        "story_mode": config.story_mode,
        "characters": _characters(existing, config),
        "generated_at": generated_at,
        "content": {
            "language": config.content.language,
            "max_post_length": config.content.max_post_length,
        },
        "generator": generator or None,
        "entries": entries,
    }


def merge_part(
    existing: Chronicle | None,
    config: ProjectConfig,
    drafts: list[Draft],
    part: int,
    generated_at: datetime,
    notes: str = "",
    labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Chronicle data with one more part appended to existing (None for the first part).

    labels: regenerate labels to record (the characters of the first part that have one).
    """
    prior = list(existing.entries) if existing else []
    base = part_base(existing, config)
    added = _entries(drafts, base, next_number(prior), None)
    note = f"part {part}: {notes}".strip() if notes else f"part {part}:"
    last_part = {"part": part, "offset_base": _format(base)}
    generator = _generator(existing, note, last_part, labels)
    return _chronicle_data(existing, config, [*prior, *added], generated_at, generator)


def replace_character_in_part(
    existing: Chronicle,
    config: ProjectConfig,
    character: str,
    drafts: list[Draft],
    base: timedelta,
    end: timedelta | None,
    generated_at: datetime,
    labels: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Chronicle data where one character's entries in [base, end) are replaced by drafts."""
    removed: set[str] = set()
    for entry in existing.entries:
        in_part = entry.publish_after >= base and (end is None or entry.publish_after < end)
        if not in_part:
            continue
        involves = character in (entry.character, entry.target_character)
        if involves or (entry.target is not None and entry.target in removed):
            removed.add(entry.entry_id)
        elif entry.target is not None:
            target = next(e for e in existing.entries if e.entry_id == entry.target)
            if target.character == character:
                removed.add(entry.entry_id)
    kept = [entry for entry in existing.entries if entry.entry_id not in removed]
    added = _entries(drafts, base, next_number(existing.entries), end)
    entries = sorted([*kept, *added], key=lambda entry: entry.publish_after)
    generator = _generator(existing, None, None, labels)
    return _chronicle_data(existing, config, entries, generated_at, generator)


def with_labels(existing: Chronicle, config: ProjectConfig, labels: dict[str, str],
                generated_at: datetime) -> dict[str, Any]:
    """The same chronicle with regenerate labels recorded (end of a regeneration, MC-21)."""
    generator = _generator(existing, None, None, labels)
    return _chronicle_data(existing, config, list(existing.entries), generated_at, generator)


def cut_at(existing: Chronicle, offset: timedelta, last_part: dict | None) -> dict[str, Any] | None:
    """The chronicle without the entries at or after offset (start of a part), or None when no
    entry is left. last_part is the generator.last_part record of the part that is now last; the
    notes of the parts after it are removed too."""
    kept = [entry for entry in existing.entries if entry.publish_after < offset]
    if not kept:
        return None
    data = existing.model_dump(mode="python")
    data["entries"] = kept
    generator = dict(existing.generator or {})
    if last_part is None:
        generator.pop("last_part", None)
    else:
        generator["last_part"] = last_part
    notes = _notes_up_to(generator.get("notes", ""), last_part["part"] if last_part else 0)
    if notes:
        generator["notes"] = notes
    else:
        generator.pop("notes", None)
    generator["suggested_check_interval"] = suggested_check_interval(kept)
    data["generator"] = generator
    return data


SUGGESTED_MIN_MINUTES = 5
SUGGESTED_MAX_MINUTES = 60


def suggested_check_interval(entries: list[ChronicleEntry]) -> int:
    """The check interval suggested for this chronicle, in whole minutes (SG-28, design §18.4).

    Half of the 10th percentile (nearest rank) of the gaps between consecutive posts (all
    characters together; reactions ignored), rounded down to a multiple of 5, between 5 and 60.
    60 when there are fewer than two posts. Callers limit it to catch_up_after when they show it.
    """
    offsets = [entry.publish_after for entry in entries if entry.kind == "post"]
    gaps = sorted(later - earlier for earlier, later in zip(offsets, offsets[1:], strict=False))
    if not gaps:
        return SUGGESTED_MAX_MINUTES
    rank = math.ceil(len(gaps) / 10)  # nearest rank: the ceil(n/10)-th smallest gap
    minutes = int(gaps[rank - 1].total_seconds() // 60) // 2
    minutes = minutes // 5 * 5
    return max(SUGGESTED_MIN_MINUTES, min(SUGGESTED_MAX_MINUTES, minutes))


def _notes_up_to(notes: str, last: int) -> str:
    """The generator notes of parts 1..last (their lines start with 'part N:')."""
    kept = []
    for line in notes.splitlines():
        match = _PART_NOTE.match(line)
        if match is None or int(match.group(1)) <= last:
            kept.append(line)
    return "\n".join(kept).strip()


def next_number(prior: list[ChronicleEntry]) -> int:
    """The number after the highest e-NNNN id, so ids stay unique after hand edits."""
    numbers = [
        int(match.group(1))
        for entry in prior
        if (match := _ID_NUMBER.match(entry.entry_id))
    ]
    return max(numbers, default=0) + 1


def _format(offset: timedelta) -> str:
    return format_duration(offset)
