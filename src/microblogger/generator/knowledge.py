"""Who knows whom, and how they relate (requirements MC-9, MC-12, MC-14, design §16.3).

Knowledge maps a knower to the characters they know of, with the relationship as a short text:
{"della": {"jim": "her husband; they love each other deeply"}}. Only blogger characters count.
It starts from knows_at_start in project.yaml and grows with the updates of stage 1. Pure
functions; the state is stored in generation-progress.yaml by the pipeline.
"""

from collections.abc import Callable, Iterable

from microblogger.common.mentions import keep_only
from microblogger.common.models import ProjectConfig
from microblogger.generator.stages import KnowledgeUpdate

Knowledge = dict[str, dict[str, str]]
Following = dict[str, list[str]]
KNOWN = "known"  # relationship text when the update gives none


def copy_knowledge(knowledge: Knowledge) -> Knowledge:
    return {knower: dict(known) for knower, known in knowledge.items()}


def with_start_values(knowledge: Knowledge, config: ProjectConfig) -> Knowledge:
    """knowledge plus the knows_at_start pairs it does not have yet (learned values win).

    Applied at every part, so a character added later starts with its start values too.
    """
    listed = set(config.character_ids)
    result = copy_knowledge(knowledge)
    for character in config.characters:
        for other, relationship in character.knows_at_start.items():
            if other in listed and other != character.id:
                result.setdefault(character.id, {}).setdefault(other, relationship or KNOWN)
    return result


def apply_updates(
    knowledge: Knowledge,
    updates: Iterable[KnowledgeUpdate],
    listed: set[str],
    involving: str | None = None,
) -> Knowledge:
    """knowledge after the stage-1 updates of a part. Updates about characters who do not blog
    are ignored. involving: keep only the updates in which this character takes part (used when
    one character is regenerated, so the others' state stays as it was)."""
    result = copy_knowledge(knowledge)
    for update in updates:
        knower, known = update.character, update.knows
        if knower not in listed or known not in listed or knower == known:
            continue
        if involving is not None and involving not in (knower, known):
            continue
        current = result.setdefault(knower, {}).get(known)
        result[knower][known] = update.relationship.strip() or current or KNOWN
    return result


def knows(knowledge: Knowledge, knower: str, known: str) -> bool:
    return known in knowledge.get(knower, {})


def known_by(knowledge: Knowledge, writer: str) -> set[str]:
    return set(knowledge.get(writer, {}))


def clean_mentions(
    text: str,
    writer: str,
    knowledge: Knowledge,
    linked: bool,
    name_of: Callable[[str], str],
) -> str:
    """Keep a placeholder @{id} only in MM mode, for a blogger character the writer knows of;
    replace the others by the plain name (MC-12)."""
    allowed = known_by(knowledge, writer) - {writer} if linked else set()
    return keep_only(text, allowed, name_of)


def knowledge_lines(knowledge: Knowledge, names: dict[str, str]) -> list[str]:
    """The knowledge state as prompt lines."""
    lines = []
    for knower in sorted(knowledge):
        for known, relationship in sorted(knowledge[knower].items()):
            lines.append(
                f"- {knower} ({names.get(knower, knower)}) knows {known} "
                f"({names.get(known, known)}): {relationship}"
            )
    return lines or ["- nobody knows any other blogger character yet"]


def following_lines(following: Following) -> list[str]:
    lines = [
        f"- {follower} follows {', '.join(sorted(followed))}"
        for follower, followed in sorted(following.items())
        if followed
    ]
    return lines or ["- nobody follows anybody yet"]
