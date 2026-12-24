"""The Story Generator pipeline (design §5.2, §16.3), one unit of work per run.

project.yaml -> source text -> one part of the source -> stages 1 to 3 (4 in MM mode)
-> chronicle.yaml (appended) -> generation-progress.yaml

A part is the source text from the progress offset, cut by batching.next_part_end. The stages run
in part_runner.py (cache hit or AI call). The chronicle is written last, and only if every stage
and every check succeeded (ERR-3). Then generation-progress.yaml records the new offset, the
knowledge state and the follows, so the next run continues from there. When the source is used
up, the progress file is marked complete.

When a character's regenerate label changed (MC-21), the run regenerates one part of that
character instead (regeneration.py), before any new part.
"""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import cast

from microblogger.common.clock import utc_now
from microblogger.common.durations import format_duration, parse_duration
from microblogger.common.errors import GenerationError
from microblogger.common.files import (
    ProjectPaths,
    load_yaml,
    resolve_project_paths,
    save_yaml_atomic,
)
from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.common.models import (
    Chronicle,
    GenerationProgress,
    PartRecord,
    ProjectConfig,
    UsageRecord,
)
from microblogger.common.project import load_project
from microblogger.common.source import read_source
from microblogger.generator import regeneration
from microblogger.generator.agent_runner import StageRunner
from microblogger.generator.batching import is_exhausted, next_part_end
from microblogger.generator.chronicle_builder import cut_at, merge_part, part_base
from microblogger.generator.interactions import InteractionContext, process, shifted
from microblogger.generator.knowledge import with_start_values
from microblogger.generator.part_runner import PartContext, StorySoFar, run_stages
from microblogger.generator.stages import (
    ChapterAnalysis,
    InteractionPlan,
    StoryPlan,
    prompt_fingerprint,
    stages_for,
)
from microblogger.generator.usage import totals
from microblogger.generator.validation import validate_chronicle

log = logging.getLogger(f"{LOGGER_NAME}.generator")

RECENT_TEXTS = 3  # posts of the chronicle shown to the model as "already published"
TEXT_KINDS = ("post", "reply", "quote")


@dataclass(frozen=True)
class RunResult:
    """What one run did. chronicle is None when the run wrote nothing."""

    complete: bool
    parts_run: int
    chronicle: Chronicle | None
    usage: list[UsageRecord] = field(default_factory=list)


def _load_config(paths: ProjectPaths) -> ProjectConfig:
    """project.yaml, with the disabled characters left out: the generator treats them as not
    listed (MC-35)."""
    config = load_project(paths).enabled_only()
    if config.generation.allow_research:
        # Refused rather than ignored: the operator asked for research the generator cannot do yet.
        raise GenerationError(
            "generation.allow_research is true, but web research is not available yet "
            "(deferred after Phase 5). Set it to false in project.yaml."
        )
    log.info(
        "project validated: story '%s', mode %s, characters %s",
        config.story.id,
        config.story_mode,
        ", ".join(config.character_ids),
    )
    return config


def _from_start_marker(text: str, marker: str | None, name: str) -> str:
    """The source from the first occurrence of marker on. No marker: the whole text."""
    if marker is None:
        return text
    index = text.find(marker)
    if index < 0:
        raise GenerationError(
            f"source.start_marker was not found in {name}. Check the text in "
            "project.yaml against the source document."
        )
    log.info("source starts at the start marker (character %d); %d characters skipped",
             index, index)
    return text[index:]


def _source_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_progress(
    paths: ProjectPaths, config: ProjectConfig, source_text: str
) -> GenerationProgress:
    """The progress file of this story, or a new one. Refuses a file of another story or source."""
    if not paths.progress.is_file():
        return GenerationProgress(
            schema_version=1,
            story_id=config.story.id,
            source_sha256=_source_sha256(source_text),
            source_length=len(source_text),
        )
    progress = load_yaml(paths.progress, GenerationProgress)
    if progress.story_id != config.story.id:
        raise GenerationError(
            f"{paths.progress.name} belongs to story '{progress.story_id}', not "
            f"'{config.story.id}'. Use a separate project folder for each story."
        )
    if progress.source_sha256 != _source_sha256(source_text):
        raise GenerationError(
            f"the source document changed since the story started ({paths.progress.name} "
            "records a different text). Restore the original source, or start the story in a "
            "new project folder."
        )
    return progress


def _marker(record: PartRecord | None) -> dict | None:
    """The generator.last_part record of a part."""
    if record is None:
        return None
    return {"part": record.part, "offset_base": format_duration(record.offset_base)}


def _check_chronicle_matches(paths: ProjectPaths, progress: GenerationProgress) -> None:
    """The chronicle and the progress file must agree on how many parts the story has.

    The chronicle records its last part (generator.last_part). One part more than the progress
    file means a run stopped between writing the chronicle and writing the progress: that part is
    removed from the chronicle (from its offset_base on), and this run makes it again from its
    caches (no AI cost). Any other difference stops the run.
    """
    done = len(progress.parts)
    if not paths.chronicle.is_file():
        if done:
            raise GenerationError(
                f"chronicle.yaml is missing, but {done} part(s) are recorded in "
                f"{paths.progress.name}. Restore chronicle.yaml, or run mb-generate with "
                "--redo-from 1 to start the story again."
            )
        return

    chronicle = load_yaml(paths.chronicle, Chronicle)
    last = _last_part_record(chronicle)
    if last is None:
        if not done:
            raise GenerationError(
                f"chronicle.yaml exists, but {paths.progress.name} records no part. Move "
                "chronicle.yaml aside to start a new story in this folder."
            )
        return
    if last["part"] == done:
        return
    if last["part"] == done + 1:
        log.warning(
            "chronicle.yaml holds part %d, but %s records %d part(s): the last run stopped "
            "before it saved the progress. Part %d is removed from the chronicle and made "
            "again from its caches.",
            last["part"],
            paths.progress.name,
            done,
            last["part"],
        )
        previous = progress.parts[-1] if progress.parts else None
        _save_cut(paths, chronicle, last["offset_base"], previous)
        return
    raise GenerationError(
        f"chronicle.yaml ends with part {last['part']}, but {paths.progress.name} records "
        f"{done} part(s). Restore the two files from the same moment, or run mb-generate with "
        "--redo-from N to make the story again from part N."
    )


def _last_part_record(chronicle: Chronicle) -> dict | None:
    """The generator.last_part record (part number and offset_base), or None when it has none."""
    last = (chronicle.generator or {}).get("last_part")
    if not isinstance(last, dict) or not isinstance(last.get("part"), int):
        return None
    try:
        offset = parse_duration(str(last.get("offset_base", "0s")))
    except ValueError:
        return None
    return {"part": last["part"], "offset_base": offset}


def _save_cut(
    paths: ProjectPaths, chronicle: Chronicle, offset: timedelta, previous: PartRecord | None
) -> None:
    """Keep the entries before offset, and save. With no entry left, the chronicle is removed."""
    data = cut_at(chronicle, offset, _marker(previous))
    if data is None:
        paths.chronicle.unlink()
        log.warning("chronicle.yaml removed: the story starts again from part 1")
        return
    cut = validate_chronicle(data)
    save_yaml_atomic(paths.chronicle, cut)
    log.info("chronicle cut back to %d entries", len(cut.entries))


def _load_chronicle(paths: ProjectPaths) -> Chronicle | None:
    return load_yaml(paths.chronicle, Chronicle) if paths.chronicle.is_file() else None


def _rewind(paths: ProjectPaths, progress: GenerationProgress, from_part: int) -> None:
    """Forget parts from_part onward: delete their caches, cut the chronicle at the part's offset,
    and rewind the progress. The next run then generates those parts again."""
    done = len(progress.parts)
    if not 1 <= from_part <= done:
        raise GenerationError(
            f"--redo-from {from_part}: the story has {done} part(s) so far; "
            f"choose a number from 1 to {done}."
        )
    record = progress.parts[from_part - 1]
    for number in range(from_part, done + 1):
        for cache in paths.root.glob(f"cache-part-{number:03d}-*.yaml"):
            cache.unlink(missing_ok=True)

    chronicle = _load_chronicle(paths)
    if chronicle is not None:
        previous = progress.parts[from_part - 2] if from_part > 1 else None
        _save_cut(paths, chronicle, record.offset_base, previous)

    progress.parts = progress.parts[: from_part - 1]
    progress.source_offset = record.source_start
    progress.complete = False
    progress.running_summary = record.summary_before
    progress.previous_plan = record.plan_before
    progress.recent_texts = list(record.recent_before)
    progress.knowledge = {k: dict(v) for k, v in record.knowledge_before.items()}
    progress.following = {k: list(v) for k, v in record.following_before.items()}
    progress.unfollowed = {k: list(v) for k, v in record.unfollowed_before.items()}
    progress.regenerations = []
    save_yaml_atomic(paths.progress, progress)
    log.info(
        "rewound to the start of part %d; parts %d to %d will be generated again",
        from_part,
        from_part,
        done,
    )


def settings_changes(progress: GenerationProgress, config: ProjectConfig) -> list[str]:
    """The models and prompts that differ from the ones the last part used (empty when none).

    Only models and prompts are compared, never the publishing settings (MC-5).
    """
    if not progress.parts:
        return []
    last = progress.parts[-1]
    changed = []
    for spec in stages_for(config.story_mode):
        model = getattr(config.generation.models, spec.model_key)
        if spec.name not in last.models:
            continue  # the stage did not run in the last part (for example a mode change)
        if last.models.get(spec.name) != model:
            changed.append(f"{spec.name} model {last.models.get(spec.name)} -> {model}")
        if last.prompt_sha256.get(spec.name) != prompt_fingerprint(spec):
            changed.append(f"{spec.name} prompt changed")
    return changed


def mode_change(chronicle: Chronicle | None, config: ProjectConfig) -> str | None:
    """A message when project.yaml's story mode differs from the chronicle's (MC-2), else None."""
    if chronicle is None or chronicle.story_mode == config.story_mode:
        return None
    return (
        f"story_mode changed from {chronicle.story_mode} (chronicle.yaml) to "
        f"{config.story_mode} (project.yaml). The chronicle depends on the mode: run "
        "mb-generate with --redo-from 1 to make the story again in the new mode, or set "
        "story_mode back."
    )


def generation_blockers(
    progress: GenerationProgress | None, chronicle: Chronicle | None, config: ProjectConfig
) -> list[str]:
    """Why the next mb-generate run would stop before any AI call: a changed story mode, or
    models or prompts that differ from the last part. Empty when nothing blocks. For the
    Project Manager's status (design §17.1); the generator raises on the same checks."""
    reasons = []
    mode = mode_change(chronicle, config)
    if mode is not None:
        reasons.append(mode)
    changes = settings_changes(progress, config) if progress is not None else []
    if changes:
        reasons.append("the settings differ from the last part (" + "; ".join(changes) + ")")
    return reasons


def _check_settings(progress: GenerationProgress, config: ProjectConfig, allow: bool) -> None:
    """Refuse to continue with a model or prompt other than the one the last part used."""
    changed = [] if allow else settings_changes(progress, config)
    if changed:
        raise GenerationError(
            "the settings differ from the last part ("
            + "; ".join(changed)
            + "). Continue with --allow-mixed-settings, or regenerate from an earlier part with "
            "--redo-from N."
        )


def _check_mode(chronicle: Chronicle | None, config: ProjectConfig) -> None:
    """The chronicle depends on the story mode (MC-2); a changed mode means regenerating."""
    message = mode_change(chronicle, config)
    if message is not None:
        raise GenerationError(message)


def _announce_complete(progress: GenerationProgress, chronicle: Chronicle | None) -> None:
    entries = len(chronicle.entries) if chronicle else 0
    log.info(
        "the story is complete: all %d part(s) of the source document are in the chronicle "
        "(%d entries)",
        len(progress.parts),
        entries,
    )


def recent_texts(chronicle: Chronicle) -> list[str]:
    """The last posts of the chronicle, with the writer's name, for the next part's prompt."""
    texts = [entry for entry in chronicle.entries if entry.kind in TEXT_KINDS]
    return [
        f"{chronicle.character_name(entry.character)}: {entry.text}"
        for entry in texts[-RECENT_TEXTS:]
    ]


def log_usage(usage: list[UsageRecord], paths: ProjectPaths) -> None:
    if not usage:
        return
    run_totals = totals(usage)
    log.info(
        "AI usage of this run: %d requests, %d input tokens, %d output tokens, "
        "estimated %s USD (see %s)",
        run_totals["requests"],
        run_totals["input_tokens"],
        run_totals["output_tokens"],
        run_totals["estimated_usd"] if run_totals["estimated_usd"] is not None else "unknown",
        paths.usage.name,
    )


def run_generator(
    project_dir: str,
    runner: StageRunner,
    now: Callable[[], datetime] = utc_now,
    *,
    redo_from: int | None = None,
    allow_mixed_settings: bool = False,
) -> RunResult:
    """Run one unit of work on a project folder: a character regeneration step when one is due,
    else the next part. Writes chronicle.yaml and records the progress."""
    paths = resolve_project_paths(project_dir)
    config = _load_config(paths)

    source_path = paths.root / config.source.document_path
    source_text = read_source(source_path)
    log.info("source read: %s (%d characters)", source_path.name, len(source_text))
    source_text = _from_start_marker(source_text, config.source.start_marker, source_path.name)

    progress = _load_progress(paths, config, source_text)
    if redo_from is not None:
        _rewind(paths, progress, redo_from)
    _check_chronicle_matches(paths, progress)
    # Read and validated before any AI call, so a broken hand edit costs nothing.
    existing = _load_chronicle(paths)
    _check_mode(existing, config)

    state = regeneration.pending(config, existing, progress)
    if state is not None and existing is not None:
        chronicle, usage = regeneration.run_step(
            paths, config, source_text, progress, state, existing, runner, now
        )
        log_usage(usage, paths)
        return RunResult(
            complete=progress.complete, parts_run=0, chronicle=chronicle, usage=usage
        )

    if progress.complete or is_exhausted(source_text, progress.source_offset):
        progress.complete = True
        if progress.parts:
            save_yaml_atomic(paths.progress, progress)
        _announce_complete(progress, existing)
        return RunResult(complete=True, parts_run=0, chronicle=None)

    _check_settings(progress, config, allow_mixed_settings)

    part = len(progress.parts) + 1
    start = progress.source_offset
    end = next_part_end(source_text, start, config.generation.batch_source_chars)
    log.info("part %d: source characters %d to %d of %d", part, start, end, len(source_text))

    knowledge_before = with_start_values(progress.knowledge, config)
    ctx = PartContext(
        config=config,
        part=part,
        part_text=source_text[start:end].strip(),
        so_far=StorySoFar(
            summary=progress.running_summary,
            previous_plan=progress.previous_plan,
            recent_texts=list(progress.recent_texts),
        ),
        knowledge=knowledge_before,
        following=progress.following,
        writers=config.character_ids,
    )
    specs = stages_for(config.story_mode)
    payloads, usage = run_stages(paths.root, specs, ctx, runner, now, paths.usage)

    drafts = list(ctx.posts)
    following, unfollowed = progress.following, progress.unfollowed
    knowledge_after = ctx.knowledge_after or knowledge_before
    if config.story_mode == "MM":
        interaction_ctx = InteractionContext(
            posts=ctx.posts,
            context=[],
            listed=ctx.listed,
            knowledge=knowledge_after,
            following=progress.following,
            unfollowed=progress.unfollowed,
            name_of=ctx.name_of,
        )
        result = process(cast(InteractionPlan, payloads["interactions"]), interaction_ctx)
        drafts += result.drafts
        following, unfollowed = result.following, result.unfollowed
        for note in interaction_ctx.notes:
            log.info("part %d: %s", part, note)
    if not drafts:
        raise GenerationError(f"part {part} produced no post; nothing was written")
    # The model counts the part from 0s; the first post of the part is moved to 0s exactly.
    first = min(draft.offset for draft in ctx.posts) if ctx.posts else timedelta(0)
    drafts = shifted(drafts, -first)

    base = part_base(existing, config)
    labels = (
        {c.id: c.regenerate for c in config.characters if c.regenerate} if part == 1 else None
    )
    blog_notes = getattr(payloads["blog_generation"], "generator_notes", "")
    chronicle = validate_chronicle(
        merge_part(existing, config, drafts, part, now(), notes=blog_notes, labels=labels)
    )
    save_yaml_atomic(paths.chronicle, chronicle)
    added = len(chronicle.entries) - (len(existing.entries) if existing else 0)
    log.info("chronicle written: %d entries (%s)", len(chronicle.entries), paths.chronicle.name)

    analysis = cast(ChapterAnalysis, payloads["chapter_analysis"])
    plan = cast(StoryPlan, payloads["story_planning"])
    progress.parts.append(
        PartRecord(
            part=part,
            source_start=start,
            source_end=end,
            entries_added=added,
            entry_id_before=existing.entries[-1].entry_id if existing else None,
            summary_before=ctx.so_far.summary,
            plan_before=ctx.so_far.previous_plan,
            recent_before=ctx.so_far.recent_texts,
            offset_base=base,
            knowledge_before=knowledge_before,
            following_before=progress.following,
            unfollowed_before=progress.unfollowed,
            characters=config.character_ids,
            models={
                spec.name: getattr(config.generation.models, spec.model_key) for spec in specs
            },
            prompt_sha256={spec.name: prompt_fingerprint(spec) for spec in specs},
            generated_at=now(),
        )
    )
    progress.source_offset = end
    progress.running_summary = analysis.running_summary
    progress.previous_plan = plan.model_dump(mode="json")
    progress.recent_texts = recent_texts(chronicle)
    progress.knowledge = knowledge_after
    progress.following = following
    progress.unfollowed = unfollowed
    progress.complete = is_exhausted(source_text, end)
    save_yaml_atomic(paths.progress, progress)
    log.info("progress saved: part %d done, source offset %d", part, end)

    if progress.complete:
        _announce_complete(progress, chronicle)
    log_usage(usage, paths)
    return RunResult(complete=progress.complete, parts_run=1, chronicle=chronicle, usage=usage)

