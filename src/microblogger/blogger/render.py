"""The text a post is published with (requirements MC-26, MC-27, design §16.5).

- SM mode: the post starts with "Name: ".
- A placeholder @{id} becomes "Name (@handle)" in MM mode when the character is listed, with a
  mention link; otherwise the plain name.
- Too long after that: links become plain names again, one at a time from the end, until the text
  fits. Still too long: the text is cut and ends with "…". Neither stops the run.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from microblogger.common.mentions import PLACEHOLDER
from microblogger.common.models import Chronicle, ChronicleEntry, ProjectConfig

ELLIPSIS = "…"


@dataclass(frozen=True)
class Rendered:
    text: str
    mentions: list[str]  # handles that appear in text as "@handle" and get a link
    notes: list[str] = field(default_factory=list)  # what was changed to fit (for the log)


def render(
    entry: ChronicleEntry,
    chronicle: Chronicle,
    config: ProjectConfig,
    handles: Mapping[str, str],
) -> Rendered:
    """The text of a post, reply or quote, ready to publish. handles: character id -> handle."""
    text = entry.text or ""
    limit = config.content.max_post_length
    linked_mode = config.story_mode == "MM"

    def name_of(character_id: str) -> str:
        character = config.character(character_id)
        return character.name if character else chronicle.character_name(character_id)

    occurrences = list(PLACEHOLDER.finditer(text))
    linked = [
        linked_mode and config.character(match.group(1)) is not None and match.group(1) in handles
        for match in occurrences
    ]
    prefix = f"{name_of(entry.character)}: " if config.story_mode == "SM" else ""

    def build() -> tuple[str, list[str]]:
        parts: list[str] = [prefix]
        mentions: list[str] = []
        position = 0
        for match, link in zip(occurrences, linked, strict=True):
            parts.append(text[position : match.start()])
            character_id = match.group(1)
            if link:
                handle = handles[character_id].removeprefix("@")
                parts.append(f"{name_of(character_id)} (@{handle})")
                if handle not in mentions:
                    mentions.append(handle)
            else:
                parts.append(name_of(character_id))
            position = match.end()
        parts.append(text[position:])
        return "".join(parts), mentions

    notes: list[str] = []
    result, mentions = build()
    while len(result) > limit and any(linked):
        last = max(index for index, link in enumerate(linked) if link)
        linked[last] = False
        notes.append(
            f"link to {occurrences[last].group(1)} removed: the text was longer than "
            f"{limit} characters"
        )
        result, mentions = build()
    if len(result) > limit:
        cut = result[: limit - len(ELLIPSIS)].rstrip() + ELLIPSIS
        notes.append(
            f"text cut from {len(result)} to {len(cut)} characters (limit {limit}); raise "
            "content.link_buffer for the next generation"
        )
        result = cut
        mentions = [handle for handle in mentions if f"@{handle}" in result]
    return Rendered(text=result, mentions=mentions, notes=notes)
