"""Running the stages of one part (design §5.2, §16.3). Used by a normal part (pipeline.py) and
by the regeneration of one character (regeneration.py).

Each stage is read from its cache file or produced by one AI call, and the cache is written
before the next stage starts. Between the stages, code (no AI) updates the knowledge after stage
1, and turns the stage-3 posts into Drafts with part-local refs (p-1, p-2...) and cleaned mention
placeholders, before stage 4 reads them.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

from pydantic import BaseModel

from microblogger.common.durations import format_duration
from microblogger.common.files import part_cache_path
from microblogger.common.logging_setup import LOGGER_NAME, log_verbose
from microblogger.common.models import (
    LANGUAGE_SOURCE,
    ChronicleEntry,
    ProjectConfig,
    UsageRecord,
)
from microblogger.generator.agent_runner import StageRunner
from microblogger.generator.cache import load_cache, write_cache
from microblogger.generator.chronicle_builder import Draft
from microblogger.generator.knowledge import (
    Following,
    Knowledge,
    apply_updates,
    clean_mentions,
    following_lines,
    knowledge_lines,
)
from microblogger.generator.stages import BlogGeneration, ChapterAnalysis, StageSpec
from microblogger.generator.usage import append_usage, make_record

log = logging.getLogger(f"{LOGGER_NAME}.generator")

_NOT_SET = "not set"
LEVEL_HINTS = {
    "low": "low: react rarely; about one reply or quote per 10 posts, a few likes.",
    "normal": "normal: about one reply or quote per 5 posts, likes now and then.",
    "high": "high: a lively exchange; about one reply or quote per 2 to 3 posts, many likes.",
}
MODE_HINTS = {
    "SS": "SS (one character on one account)",
    "SM": "SM (several characters share one account; each post gets the writer's name in front)",
    "MM": "MM (each character has their own account; characters can mention and react)",
}


@dataclass(frozen=True)
class StorySoFar:
    """What the earlier parts left for the next one: summary, last plan, last posts."""

    summary: str
    previous_plan: dict | None
    recent_texts: list[str]


@dataclass
class PartContext:
    """Everything the stages of one part read, and what code adds between the stages."""

    config: ProjectConfig
    part: int
    part_text: str
    so_far: StorySoFar
    knowledge: Knowledge  # before the part
    following: Following  # before the part
    writers: list[str]  # characters whose posts this run plans and writes
    other_posts: list[ChronicleEntry] = field(default_factory=list)  # regeneration context
    part_base: timedelta = timedelta(0)  # start of the part (to show other_posts relative)
    focus: str | None = None  # regeneration: the regenerated character
    knowledge_after: Knowledge | None = None  # after stage 1
    posts: list[Draft] = field(default_factory=list)  # after stage 3
    notes: list[str] = field(default_factory=list)

    @property
    def listed(self) -> set[str]:
        return set(self.config.character_ids)

    def name_of(self, character_id: str) -> str:
        character = self.config.character(character_id)
        return character.name if character else character_id

    @property
    def names(self) -> dict[str, str]:
        return {c.id: c.name for c in self.config.characters}


def _project_lines(ctx: PartContext) -> list[str]:
    """The parts of project.yaml every stage prompt relies on (prompts/*.md, SG-7, SG-13)."""
    config = ctx.config
    schedule = config.schedule
    frequency = format_duration(schedule.frequency) if schedule.frequency is not None else _NOT_SET
    hours = schedule.allowed_hours
    allowed_hours = ", ".join(str(hour) for hour in hours) if hours else _NOT_SET
    content = config.content
    lines = [
        f"Story: {config.story.title}",
        f"Story mode: {MODE_HINTS[config.story_mode]}",
        "Blogger characters (id: name, identity, perspective):",
        *[
            f"- {c.id}: {c.name}, {c.identity or _NOT_SET}, {c.perspective}"
            for c in config.characters
        ],
        f"Write posts for: {', '.join(ctx.writers)}",
        _language_line(content.language),
        f"Writing style: {content.writing_style or _NOT_SET}",
        f"Maximum post length: {content.generation_length} characters "
        f"(the platform limit is {content.max_post_length}; {content.link_buffer} are kept for "
        "names and links)",
        "Mentions: "
        + (
            "to mention another blogger character the writer knows of, write @{id}, for "
            "example @{" + config.characters[-1].id + "}. Name every other person in plain text."
            if config.story_mode == "MM"
            else "write every name in plain text; never write @{...}."
        ),
        "Guidelines:",
        *[f"- {rule}" for rule in content.guidelines],
        *_secret_rule(config),
        "Schedule (for each character):",
        f"- Frequency (time between posts): {frequency}",
        f"- Maximum posts per calendar day: {schedule.max_posts_per_calendar_day or _NOT_SET}",
        f"- Allowed hours (soft hint): {allowed_hours}",
        f"- Timezone: {schedule.timezone}",
    ]
    return lines


def _language_line(language: str) -> str:
    """The language rule of every stage (SG-27). With "source", the model is told to write in the
    language of the source text; the code does not check it."""
    if language == LANGUAGE_SOURCE:
        return (
            "Language: write every post and every reaction in the language of the source text "
            "(the language the part below is written in)."
        )
    return f"Language: {language}"


def _secret_rule(config: ProjectConfig) -> list[str]:
    """With several characters, a guideline against posting secrets (MC-17 e). Stated in the
    request as well as in the prompts, because a model follows the request more closely."""
    if config.story_mode == "SS":
        return []
    names = ", ".join(c.name for c in config.characters)
    return [
        f"- Posts are public, and every blogger character ({names}) reads them. A character "
        "never posts what they hide from another of them (a surprise, a plan, a secret, a gift):"
        " they hint at it in words the other could not understand, or leave it out, until the "
        "source reveals it to that character."
    ]


def _other_post_lines(ctx: PartContext) -> list[str]:
    lines = []
    for entry in ctx.other_posts:
        offset = format_duration(entry.publish_after - ctx.part_base)
        kind = "" if entry.kind == "post" else f" ({entry.kind} to {entry.target})"
        lines.append(f"- {entry.entry_id} {entry.character} at {offset}{kind}: {entry.text}")
    return lines


def _post_lines(posts: list[Draft]) -> list[str]:
    return [
        f"- {post.ref} {post.character} at {format_duration(post.offset)}: {post.text}"
        for post in posts
    ]


def build_stage_input(spec: StageSpec, ctx: PartContext, previous: dict[str, BaseModel]) -> str:
    """Text sent to the model for one stage of one part.

    project.yaml, the part's source text (stage 1), what earlier parts left (story so far), the
    knowledge state, and the output of earlier stages of this part.
    """
    config = ctx.config
    lines = _project_lines(ctx)
    lines += [
        "",
        f"Part {ctx.part} of the story. Target: about {config.generation.batch_entries} posts "
        "for this part. The publish_after values of this part count from 0s at its start.",
    ]
    if ctx.focus is not None:
        lines += [
            f"Only {ctx.focus} is being written now. The other characters' posts of this part "
            "are already written (listed below); do not rewrite or repeat them.",
        ]
    if ctx.part > 1:
        lines += ["", "Story so far:", f"Running summary: {ctx.so_far.summary}"]
        lines += ["Last posts already in the chronicle:"]
        lines += [f"- {text}" for text in ctx.so_far.recent_texts]
    knowledge = ctx.knowledge if spec.name == "chapter_analysis" else ctx.knowledge_after
    lines += ["", "Who knows whom (blogger characters only):"]
    lines += knowledge_lines(knowledge if knowledge is not None else ctx.knowledge, ctx.names)
    if spec.name == "story_planning" and ctx.so_far.previous_plan is not None:
        lines += [
            "",
            "Plan of the previous part (later parts may adjust it):",
            json.dumps(ctx.so_far.previous_plan, ensure_ascii=False, indent=2),
        ]
    if spec.name == "chapter_analysis":
        lines += ["", "Source text of this part:", ctx.part_text]
    if spec.name != "chapter_analysis" and ctx.other_posts:
        lines += ["", "Posts of the other characters in this part (already written):"]
        lines += _other_post_lines(ctx)
    if spec.name == "interactions":
        lines += ["", "Who follows whom before this part:", *following_lines(ctx.following)]
        lines += ["", f"Interaction level: {LEVEL_HINTS[config.interaction_level]}"]
        lines += ["", "Posts of this part (react to these):", *_post_lines(ctx.posts)]
        analysis = previous.get("chapter_analysis")
        if analysis is not None:
            lines += [
                "",
                "Output of stage chapter_analysis:",
                json.dumps(analysis.model_dump(mode="json"), ensure_ascii=False, indent=2),
            ]
        return "\n".join(lines)
    for name, payload in previous.items():
        lines += [
            "",
            f"Output of stage {name}:",
            json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, indent=2),
        ]
    return "\n".join(lines)


def posts_from_blog(blog: BlogGeneration, ctx: PartContext) -> list[Draft]:
    """The stage-3 posts as Drafts: only the characters being written, mentions cleaned (MC-12)."""
    knowledge = ctx.knowledge_after if ctx.knowledge_after is not None else ctx.knowledge
    linked = ctx.config.story_mode == "MM"
    drafts = []
    for post in blog.entries:
        writer = post.character or (ctx.writers[0] if len(ctx.writers) == 1 else "")
        if writer not in ctx.writers:
            ctx.notes.append(
                f"post {post.entry_id} dropped: its character '{post.character}' is not one of "
                f"{', '.join(ctx.writers)}"
            )
            continue
        drafts.append(
            Draft(
                ref=f"p-{len(drafts) + 1}",
                character=writer,
                kind="post",
                offset=post.publish_after,
                text=clean_mentions(post.text, writer, knowledge, linked, ctx.name_of),
                in_story_time=post.in_story_time,
                notes=post.notes,
            )
        )
    return drafts


def run_stages(
    root: Path,
    specs: tuple[StageSpec, ...],
    ctx: PartContext,
    runner: StageRunner,
    now: Callable[[], datetime],
    usage_path: Path,
    cache_suffix: str = "",
) -> tuple[dict[str, BaseModel], list[UsageRecord]]:
    """Run the stages of a part in order; cache hits skip the AI call. Fills ctx.knowledge_after
    and ctx.posts. Returns the payloads and the usage records of the AI calls made."""
    payloads: dict[str, BaseModel] = {}
    usage: list[UsageRecord] = []
    for number, spec in enumerate(specs, start=1):
        log.info("")
        log.info(
            "--- part %d, stage %d of %d: %s started%s ---",
            ctx.part,
            number,
            len(specs),
            spec.name,
            f" ({ctx.focus} only)" if ctx.focus else "",
        )
        cache_path = part_cache_path(root, ctx.part, spec.name, cache_suffix)
        cached = load_cache(cache_path, spec)
        if cached is not None:
            log.info("stage %s: cache hit (%s), AI call skipped", spec.name, cache_path.name)
            payloads[spec.name] = cached
        else:
            model = getattr(ctx.config.generation.models, spec.model_key)
            user_input = build_stage_input(spec, ctx, payloads)
            log.info("stage %s: cache miss, AI call with model %s", spec.name, model)
            log_verbose(
                f"stage {spec.name}: input {len(user_input)} characters, "
                f"prompt {spec.prompt_path.name}"
            )
            result = runner.run_stage(spec, user_input, model)
            if result.usage:
                # Recorded before the cache is written, so a call that is paid for is never lost.
                record = make_record(now(), ctx.part, spec.name, result.model, result.usage)
                append_usage(usage_path, record)
                usage.append(record)
            write_cache(cache_path, spec, result.payload, result.model, result.parameters, now())
            log.info(
                "stage %s: done; model %s; settings %s; cache written (%s)",
                spec.name,
                result.model,
                result.parameters,
                cache_path.name,
            )
            payloads[spec.name] = result.payload
        if spec.name == "chapter_analysis":
            analysis = cast(ChapterAnalysis, payloads[spec.name])
            ctx.knowledge_after = apply_updates(
                ctx.knowledge, analysis.knowledge, ctx.listed, involving=ctx.focus
            )
        if spec.name == "blog_generation":
            ctx.posts = posts_from_blog(cast(BlogGeneration, payloads[spec.name]), ctx)
    for note in ctx.notes:
        log.warning("part %d: %s", ctx.part, note)
    return payloads, usage
