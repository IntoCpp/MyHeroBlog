"""Build the Story Chronicle data from the Generation Request and the stage-3 output (design §5.7).

The request supplies the story identity and content limits, so the AI output cannot change them.

A story is built in parts (one part per mb-generate run). merge_part appends a part to the
chronicle that is already on disk: it gives the new entries the next free entry ids, and it moves
their offsets to start after the last entry, one frequency step later. The model numbers each
part from e-0001 and counts offsets from 0s, so the tool has to do this.

merge_part also records the last part in the chronicle (generator.last_part: its number and its
first entry id). The pipeline compares it with generation-progress.yaml at start, to find a part
that was written to the chronicle by a run that stopped before it recorded the progress.
"""

import re
from datetime import datetime, timedelta
from typing import Any

from microblogger.common.models import Chronicle, ChronicleEntry, GenerationRequest
from microblogger.generator.stages import BlogGeneration

_ID_NUMBER = re.compile(r"^e-(\d+)$")


def build_chronicle_data(
    request: GenerationRequest, blog: BlogGeneration, generated_at: datetime
) -> dict[str, Any]:
    """Chronicle data for a story whose first part is blog (no earlier parts)."""
    return merge_part(None, request, blog, part=1, generated_at=generated_at)


def merge_part(
    existing: Chronicle | None,
    request: GenerationRequest,
    blog: BlogGeneration,
    part: int,
    generated_at: datetime,
) -> dict[str, Any]:
    """Chronicle data with one more part appended to existing (None for the first part)."""
    prior: list[ChronicleEntry] = list(existing.entries) if existing else []
    base = _next_base(prior, request)
    first_number = _next_number(prior)
    added = [
        ChronicleEntry(
            entry_id=f"e-{first_number + index:04d}",
            publish_after=base + entry.publish_after,
            text=entry.text,
            in_story_time=entry.in_story_time,
            notes=entry.notes,
        )
        for index, entry in enumerate(blog.entries)
    ]
    note = f"part {part}: {blog.generator_notes}".strip()
    previous_notes = (existing.generator or {}).get("notes", "") if existing else ""
    notes = f"{previous_notes}\n{note}".strip() if previous_notes else note
    return {
        "schema_version": 1,
        "story": {
            "id": request.story.id,
            "title": request.story.title,
            "character_name": request.character.name,
        },
        "generated_at": generated_at,
        "content": {
            "language": request.content.language,
            "max_post_length": request.content.max_post_length,
        },
        "generator": {
            "notes": notes,
            # Lets the next run see that this part reached the chronicle (crash check, design §9).
            "last_part": {"part": part, "first_entry": added[0].entry_id if added else None},
        },
        "entries": [*prior, *added],
    }


def _next_base(prior: list[ChronicleEntry], request: GenerationRequest) -> timedelta:
    """Offset of the first entry of a new part: after the last entry, one frequency step later."""
    if not prior:
        return timedelta(0)
    step = request.schedule.frequency or timedelta(0)
    return max(entry.publish_after for entry in prior) + step


def _next_number(prior: list[ChronicleEntry]) -> int:
    """The number after the highest e-NNNN id, so ids stay unique after hand edits."""
    numbers = [
        int(match.group(1))
        for entry in prior
        if (match := _ID_NUMBER.match(entry.entry_id))
    ]
    return max(numbers, default=0) + 1
