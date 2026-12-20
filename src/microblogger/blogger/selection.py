"""Which chronicle entries a run may publish (requirements MC-24, MC-25, design §16.5).

An entry is publishable when its character is listed in project.yaml; in SS and SM mode, only
posts are (linked interactions are skipped silently); a reaction needs a publishable target, and
a follow or unfollow needs a listed target character. Pure functions, no I/O.
"""

from microblogger.common.models import Chronicle, ChronicleEntry, ProjectConfig


def publishable(chronicle: Chronicle, config: ProjectConfig) -> list[ChronicleEntry]:
    """The entries this project publishes, in chronicle order."""
    listed = set(config.character_ids)
    linked = config.story_mode == "MM"
    kept: set[str] = set()
    result: list[ChronicleEntry] = []
    for entry in chronicle.entries:
        if entry.character not in listed:
            continue
        if entry.kind != "post" and not linked:
            continue
        if entry.target is not None and entry.target not in kept:
            continue
        if entry.target_character is not None and entry.target_character not in listed:
            continue
        kept.add(entry.entry_id)
        result.append(entry)
    return result


def describe(entry: ChronicleEntry) -> str:
    """Short form of an entry for log lines: "jim reply to e-0003", "della post"."""
    if entry.target is not None:
        relation = "to" if entry.kind == "reply" else "of"
        return f"{entry.character} {entry.kind} {relation} {entry.target}"
    if entry.target_character is not None:
        return f"{entry.character} {entry.kind} {entry.target_character}"
    return f"{entry.character} {entry.kind}"
