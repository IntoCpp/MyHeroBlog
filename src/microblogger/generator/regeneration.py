"""Regenerate one character, part by part (requirements MC-21, MC-22, design §16.4).

A character is due for regeneration when its regenerate label in project.yaml differs from the
label stored in the chronicle (generator.regenerated). The tool never writes project.yaml: the
label is stored in the chronicle when the last part is done, so the next run sees the same label
and continues the story.

One run regenerates one part of one character, like a normal run makes one part:

1. stage 1 runs again on the part, so the character's knowledge is known;
2. stage 2 plans only that character's posts, with the other posts of the part as context;
3. stage 3 writes them;
4. in MM mode, stage 4 returns only reactions that involve the character.

The character's entries in the part's offset range, and the reactions that involve them, are
replaced. Replacing is idempotent, so a run that stopped between the chronicle and the progress
write is repaired by running again (from the cache files, at no AI cost).
"""

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import cast

from microblogger.common.files import ProjectPaths, save_yaml_atomic
from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.common.models import (
    Chronicle,
    ChronicleEntry,
    GenerationProgress,
    ProjectConfig,
    RegenerationState,
    UsageRecord,
)
from microblogger.generator.agent_runner import StageRunner
from microblogger.generator.chronicle_builder import Draft, replace_character_in_part
from microblogger.generator.interactions import InteractionContext, process
from microblogger.generator.knowledge import Following, Knowledge, with_start_values
from microblogger.generator.part_runner import PartContext, StorySoFar, run_stages
from microblogger.generator.stages import InteractionPlan, stages_for
from microblogger.generator.validation import validate_chronicle

log = logging.getLogger(f"{LOGGER_NAME}.generator")

TEXT_KINDS = ("post", "reply", "quote")
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]+")


def label_slug(label: str) -> str:
    """The label as it appears in a cache file name."""
    return _UNSAFE.sub("-", label).strip("-") or "label"


def cache_suffix(state: RegenerationState) -> str:
    return f"-regen-{state.character}-{label_slug(state.label)}"


def pending(
    config: ProjectConfig, chronicle: Chronicle | None, progress: GenerationProgress
) -> RegenerationState | None:
    """The regeneration to work on now, or None. Updates progress.regenerations (not saved).

    Nothing is regenerated before the first part: the first part writes every character and
    records their labels.
    """
    if chronicle is None or not progress.parts:
        return None
    stored = chronicle.regenerated_labels()
    wanted = {c.id: c.regenerate for c in config.characters if c.regenerate}
    states = []
    for state in progress.regenerations:
        # A removed character, or a label changed back or again, ends or restarts the work.
        if wanted.get(state.character) == state.label:
            states.append(state)
    for character in config.characters:
        label = wanted.get(character.id)
        if label is None or stored.get(character.id) == label:
            continue
        if not any(s.character == character.id for s in states):
            states.append(RegenerationState(character=character.id, label=label))
            log.info(
                "character %s: regenerate label '%s' differs from the chronicle ('%s'); it is "
                "regenerated for the %d part(s) so far, one part per run",
                character.id,
                label,
                stored.get(character.id, "none"),
                len(progress.parts),
            )
    progress.regenerations = states
    return states[0] if states else None


def _without(knowledge: Knowledge, character: str) -> Knowledge:
    return {
        knower: {known: rel for known, rel in known_map.items() if known != character}
        for knower, known_map in knowledge.items()
        if knower != character
    }


def _following_without(following: Following, character: str) -> Following:
    return {
        follower: [f for f in followed if f != character]
        for follower, followed in following.items()
        if follower != character
    }


def _state_before(
    state: RegenerationState,
    knowledge: Knowledge,
    following: Following,
    unfollowed: Following,
    config: ProjectConfig,
) -> tuple[Knowledge, Following, Following]:
    """The knowledge and follows before the part, with the regenerated character's own values."""
    who = state.character
    knowledge = _without(knowledge, who)
    if state.knowledge:
        knowledge[who] = dict(state.knowledge)
    for knower, relationship in state.known_by.items():
        knowledge.setdefault(knower, {})[who] = relationship
    knowledge = with_start_values(knowledge, config)
    following = _following_without(following, who)
    following[who] = list(state.following)
    for follower in state.followers:
        following.setdefault(follower, []).append(who)
    unfollowed = _following_without(unfollowed, who)
    unfollowed[who] = list(state.unfollowed)
    return knowledge, following, unfollowed


def _context_entries(
    chronicle: Chronicle, who: str, base: timedelta, end: timedelta | None
) -> list[ChronicleEntry]:
    """The other characters' text entries of the part that stay after the replacement."""
    removed: set[str] = set()
    by_id = {entry.entry_id: entry for entry in chronicle.entries}
    kept = []
    for entry in chronicle.entries:
        if entry.publish_after < base or (end is not None and entry.publish_after >= end):
            continue
        target = by_id.get(entry.target) if entry.target else None
        involves = who in (entry.character, entry.target_character) or (
            target is not None and (target.character == who or target.entry_id in removed)
        )
        if involves:
            removed.add(entry.entry_id)
        elif entry.kind in TEXT_KINDS:
            kept.append(entry)
    return kept


def run_step(
    paths: ProjectPaths,
    config: ProjectConfig,
    source_text: str,
    progress: GenerationProgress,
    state: RegenerationState,
    chronicle: Chronicle,
    runner: StageRunner,
    now: Callable[[], datetime],
) -> tuple[Chronicle, list[UsageRecord]]:
    """Regenerate one part of one character. Saves the chronicle, then the progress."""
    who = state.character
    done = len(progress.parts)
    record = progress.parts[state.next_part - 1]
    base = record.offset_base
    end = progress.parts[state.next_part].offset_base if state.next_part < done else None
    log.info(
        "regenerating %s (label '%s'): part %d of %d", who, state.label, record.part, done
    )

    knowledge, following, unfollowed = _state_before(
        state, record.knowledge_before, record.following_before, record.unfollowed_before, config
    )
    context = _context_entries(chronicle, who, base, end)
    ctx = PartContext(
        config=config,
        part=record.part,
        part_text=source_text[record.source_start : record.source_end].strip(),
        so_far=StorySoFar(
            summary=record.summary_before,
            previous_plan=record.plan_before,
            recent_texts=list(record.recent_before),
        ),
        knowledge=knowledge,
        following=following,
        writers=[who],
        other_posts=context,
        part_base=base,
        focus=who,
    )
    payloads, usage = run_stages(
        paths.root,
        stages_for(config.story_mode),
        ctx,
        runner,
        now,
        paths.usage,
        cache_suffix=cache_suffix(state),
    )
    knowledge_after = ctx.knowledge_after or knowledge
    drafts = list(ctx.posts)
    if config.story_mode == "MM":
        context_drafts = [
            Draft(
                ref=entry.entry_id,
                character=entry.character,
                kind=entry.kind,
                offset=entry.publish_after - base,
                text=entry.text,
                target=entry.target,
            )
            for entry in context
        ]
        interaction_ctx = InteractionContext(
            posts=ctx.posts,
            context=context_drafts,
            listed=ctx.listed,
            knowledge=knowledge_after,
            following=following,
            unfollowed=unfollowed,
            name_of=ctx.name_of,
            focus=who,
        )
        result = process(cast(InteractionPlan, payloads["interactions"]), interaction_ctx)
        for note in interaction_ctx.notes:
            log.info("part %d: %s", record.part, note)
        drafts += result.drafts
        following, unfollowed = result.following, result.unfollowed

    last = state.next_part >= done
    data = replace_character_in_part(
        chronicle,
        config,
        who,
        drafts,
        base,
        end,
        now(),
        labels={who: state.label} if last else None,
    )
    updated = validate_chronicle(data)
    save_yaml_atomic(paths.chronicle, updated)
    log.info(
        "chronicle written: part %d of %s regenerated (%d new entries)",
        record.part,
        who,
        len(drafts),
    )

    state.knowledge = dict(knowledge_after.get(who, {}))
    state.known_by = {k: v[who] for k, v in knowledge_after.items() if who in v and k != who}
    state.following = list(following.get(who, []))
    state.followers = sorted(f for f, followed in following.items() if who in followed)
    state.unfollowed = list(unfollowed.get(who, []))
    state.next_part += 1
    if last:
        _finish(progress, state)
        log.info("character %s regenerated; label '%s' stored in the chronicle", who, state.label)
    save_yaml_atomic(paths.progress, progress)
    return updated, usage


def _finish(progress: GenerationProgress, state: RegenerationState) -> None:
    """Carry the regenerated character's final state into the story state."""
    who = state.character
    knowledge = _without(progress.knowledge, who)
    if state.knowledge:
        knowledge[who] = dict(state.knowledge)
    for knower, relationship in state.known_by.items():
        knowledge.setdefault(knower, {})[who] = relationship
    progress.knowledge = knowledge
    following = _following_without(progress.following, who)
    following[who] = list(state.following)
    for follower in state.followers:
        following.setdefault(follower, []).append(who)
    progress.following = following
    unfollowed = _following_without(progress.unfollowed, who)
    unfollowed[who] = list(state.unfollowed)
    progress.unfollowed = unfollowed
    progress.regenerations = [s for s in progress.regenerations if s.character != who]
