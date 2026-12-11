"""The Story Generator pipeline (design §5.2), one part per run.

request -> source text -> one part of the source -> stages 1 to 3 -> chronicle.yaml (appended)

A part is the source text from the progress offset, cut by batching.next_part_end. Each stage of
the part is read from its cache file or produced by one AI call, and the cache is written before
the next stage starts. The chronicle is written last, and only if every stage and every check
succeeded (ERR-3). Then generation-progress.yaml records the new offset, so the next run continues
from there. When the source is used up, the progress file is marked complete.
"""

import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import cast

from pydantic import BaseModel

from microblogger.common.clock import utc_now
from microblogger.common.durations import format_duration
from microblogger.common.errors import GenerationError
from microblogger.common.files import (
    ProjectPaths,
    load_yaml,
    part_cache_path,
    resolve_project_paths,
    save_yaml_atomic,
)
from microblogger.common.logging_setup import LOGGER_NAME, log_verbose
from microblogger.common.models import (
    Chronicle,
    GenerationProgress,
    GenerationRequest,
    PartRecord,
    UsageRecord,
)
from microblogger.common.source import read_source
from microblogger.generator.agent_runner import StageRunner
from microblogger.generator.batching import is_exhausted, next_part_end
from microblogger.generator.cache import load_cache, write_cache
from microblogger.generator.chronicle_builder import merge_part
from microblogger.generator.stages import (
    STAGES,
    BlogGeneration,
    ChapterAnalysis,
    StageSpec,
    StoryPlan,
    prompt_fingerprint,
)
from microblogger.generator.usage import append_usage, make_record, totals
from microblogger.generator.validation import validate_chronicle

log = logging.getLogger(f"{LOGGER_NAME}.generator")

RECENT_TEXTS = 3  # posts of the chronicle shown to the model as "already published"
_PART_NOTE = re.compile(r"^part (\d+):")
_NOT_SET = "not set"


@dataclass(frozen=True)
class RunResult:
    """What one run did. chronicle is None when the run wrote nothing."""

    complete: bool
    parts_run: int
    chronicle: Chronicle | None
    usage: list[UsageRecord] = field(default_factory=list)


@dataclass(frozen=True)
class StorySoFar:
    """What the earlier parts left for the next one: summary, last plan, last posts."""

    summary: str
    previous_plan: dict | None
    recent_texts: list[str]


def _request_lines(request: GenerationRequest) -> list[str]:
    """The parts of the request every stage prompt relies on (prompts/*.md, SG-7, SG-13)."""
    schedule = request.schedule
    frequency = format_duration(schedule.frequency) if schedule.frequency is not None else _NOT_SET
    hours = schedule.allowed_hours
    allowed_hours = ", ".join(str(hour) for hour in hours) if hours else _NOT_SET
    return [
        f"Story: {request.story.title}",
        f"Character: {request.character.name} ({request.character.identity})",
        f"Perspective: {request.character.perspective}",
        f"Language: {request.content.language}",
        f"Writing style: {request.content.writing_style or _NOT_SET}",
        f"Maximum post length: {request.content.max_post_length} characters",
        "Guidelines:",
        *[f"- {rule}" for rule in request.content.guidelines],
        "Schedule:",
        f"- Frequency (time between posts): {frequency}",
        f"- Maximum posts per calendar day: {schedule.max_posts_per_calendar_day or _NOT_SET}",
        f"- Allowed hours (soft hint): {allowed_hours}",
        f"- Timezone: {schedule.timezone}",
    ]


def build_stage_input(
    spec: StageSpec,
    request: GenerationRequest,
    part_text: str,
    previous: dict[str, BaseModel],
    part: int,
    so_far: StorySoFar,
) -> str:
    """Text sent to the model for one stage of one part.

    The request, the part's source text (stage 1), what earlier parts left (story so far), and
    the output of earlier stages of this part.
    """
    lines = _request_lines(request)
    lines += [
        "",
        f"Part {part} of the story. Target: about {request.generation.batch_entries} posts "
        "for this part. The publish_after values of this part count from 0s at its start.",
    ]
    if part > 1:
        lines += ["", "Story so far:", f"Running summary: {so_far.summary}"]
        lines += ["Last posts already in the chronicle:"]
        lines += [f"- {text}" for text in so_far.recent_texts]
    if spec.name == "story_planning" and so_far.previous_plan is not None:
        lines += [
            "",
            "Plan of the previous part (later parts may adjust it):",
            json.dumps(so_far.previous_plan, ensure_ascii=False, indent=2),
        ]
    if spec.name == "chapter_analysis":
        lines += ["", "Source text of this part:", part_text]
    for name, payload in previous.items():
        lines += [
            "",
            f"Output of stage {name}:",
            json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, indent=2),
        ]
    return "\n".join(lines)


def _load_request(path: Path) -> GenerationRequest:
    request = load_yaml(path, GenerationRequest)
    if request.generation.allow_research:
        # Refused rather than ignored: the operator asked for research the generator cannot do yet.
        raise GenerationError(
            "generation.allow_research is true, but web research is not available yet "
            "(deferred after Phase 5). Set it to false in generation-request.yaml."
        )
    log.info("request validated: story '%s'", request.story.id)
    return request


def _from_start_marker(text: str, marker: str | None, name: str) -> str:
    """The source from the first occurrence of marker on. No marker: the whole text."""
    if marker is None:
        return text
    index = text.find(marker)
    if index < 0:
        raise GenerationError(
            f"source.start_marker was not found in {name}. Check the text in "
            "generation-request.yaml against the source document."
        )
    log.info("source starts at the start marker (character %d); %d characters skipped",
             index, index)
    return text[index:]


def _source_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _load_progress(
    paths: ProjectPaths, request: GenerationRequest, source_text: str
) -> GenerationProgress:
    """The progress file of this story, or a new one. Refuses a file of another story or source."""
    if not paths.progress.is_file():
        return GenerationProgress(
            schema_version=1,
            story_id=request.story.id,
            source_sha256=_source_sha256(source_text),
            source_length=len(source_text),
        )
    progress = load_yaml(paths.progress, GenerationProgress)
    if progress.story_id != request.story.id:
        raise GenerationError(
            f"{paths.progress.name} belongs to story '{progress.story_id}', not "
            f"'{request.story.id}'. Use a separate project folder for each story."
        )
    if progress.source_sha256 != _source_sha256(source_text):
        raise GenerationError(
            f"the source document changed since the story started ({paths.progress.name} "
            "records a different text). Restore the original source, or start the story in a "
            "new project folder."
        )
    return progress


def _check_chronicle_matches(paths: ProjectPaths, progress: GenerationProgress) -> None:
    """The chronicle and the progress file must agree on how many parts the story has.

    The chronicle records its last part (generator.last_part). One part more than the progress
    file means a run stopped between writing the chronicle and writing the progress: that part is
    removed from the chronicle, and this run makes it again from its caches (no AI cost). Any
    other difference stops the run. A chronicle without the record (made before it existed) is
    checked only for whether the story has started.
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
        _remove_unrecorded_part(paths, chronicle, progress, last)
        return
    raise GenerationError(
        f"chronicle.yaml ends with part {last['part']}, but {paths.progress.name} records "
        f"{done} part(s). Restore the two files from the same moment, or run mb-generate with "
        "--redo-from N to make the story again from part N."
    )


def _last_part_record(chronicle: Chronicle) -> dict | None:
    """The generator.last_part record of the chronicle, or None when it has none."""
    last = (chronicle.generator or {}).get("last_part")
    if not isinstance(last, dict) or not isinstance(last.get("part"), int):
        return None
    return last


def _remove_unrecorded_part(
    paths: ProjectPaths, chronicle: Chronicle, progress: GenerationProgress, last: dict
) -> None:
    """Cut the part that the progress file does not record from the chronicle (crash repair)."""
    part = last["part"]
    ids = [entry.entry_id for entry in chronicle.entries]
    first = last.get("first_entry")
    if first is not None and first not in ids:
        raise GenerationError(
            f"chronicle.yaml holds part {part}, which {paths.progress.name} does not record, "
            f"and its first entry '{first}' is not in chronicle.yaml, so the part cannot be "
            "removed safely. Run mb-generate with --redo-from N to make the story again from "
            "part N."
        )
    keep = ids.index(first) if first is not None else len(ids)
    log.warning(
        "chronicle.yaml holds part %d, but %s records %d part(s): the last run stopped before "
        "it saved the progress. Part %d is removed from the chronicle (%d entries) and made "
        "again from its caches.",
        part,
        paths.progress.name,
        len(progress.parts),
        part,
        len(ids) - keep,
    )
    previous = progress.parts[-1] if progress.parts else None
    _save_cut_chronicle(paths, chronicle, keep, part, previous)


def _save_cut_chronicle(
    paths: ProjectPaths,
    chronicle: Chronicle,
    keep: int,
    from_part: int,
    previous: PartRecord | None,
) -> None:
    """Keep the first keep entries and the notes of the parts before from_part, and save.

    previous is the progress record of the part that is now last. With no entry left, the
    chronicle file is removed.
    """
    kept = chronicle.entries[:keep]
    if not kept:
        paths.chronicle.unlink()
        log.warning("chronicle.yaml removed: the story starts again from part 1")
        return
    generator: dict = {}
    notes = _notes_before(chronicle, from_part)
    if notes:
        generator["notes"] = notes
    marker = _marker_for(kept, previous)
    if marker is not None:
        generator["last_part"] = marker
    cut = chronicle.model_copy(update={"entries": kept, "generator": generator or None})
    save_yaml_atomic(paths.chronicle, cut)
    log.info("chronicle cut back to %d entries", len(kept))


def _marker_for(entries: list, record: PartRecord | None) -> dict | None:
    """The generator.last_part record for a recorded part, or None when it cannot be found."""
    if record is None:
        return None
    if record.entries_added == 0:
        return {"part": record.part, "first_entry": None}
    ids = [entry.entry_id for entry in entries]
    if record.entry_id_before is None:
        index = 0
    elif record.entry_id_before in ids:
        index = ids.index(record.entry_id_before) + 1
    else:
        return None
    if index >= len(ids):
        return None
    return {"part": record.part, "first_entry": ids[index]}


def _load_chronicle(path: Path) -> Chronicle | None:
    return load_yaml(path, Chronicle) if path.is_file() else None


def _rewind(paths: ProjectPaths, progress: GenerationProgress, from_part: int) -> None:
    """Forget parts from_part onward: delete their caches, cut the chronicle, rewind the offset.

    The next run then generates those parts again, with the current model and prompts.
    """
    done = len(progress.parts)
    if not 1 <= from_part <= done:
        raise GenerationError(
            f"--redo-from {from_part}: the story has {done} part(s) so far; "
            f"choose a number from 1 to {done}."
        )
    record = progress.parts[from_part - 1]
    for number in range(from_part, done + 1):
        for spec in STAGES:
            part_cache_path(paths.root, number, spec.name).unlink(missing_ok=True)

    chronicle = _load_chronicle(paths.chronicle)
    if chronicle is not None:
        if record.entry_id_before is None:
            keep = 0
        else:
            ids = [entry.entry_id for entry in chronicle.entries]
            if record.entry_id_before not in ids:
                raise GenerationError(
                    f"entry '{record.entry_id_before}' is not in chronicle.yaml, so the chronicle "
                    "cannot be cut back safely. Restore the entry, or move chronicle.yaml aside."
                )
            keep = ids.index(record.entry_id_before) + 1
        previous = progress.parts[from_part - 2] if from_part > 1 else None
        _save_cut_chronicle(paths, chronicle, keep, from_part, previous)

    progress.parts = progress.parts[: from_part - 1]
    progress.source_offset = record.source_start
    progress.complete = False
    progress.running_summary = record.summary_before
    progress.previous_plan = record.plan_before
    progress.recent_texts = list(record.recent_before)
    save_yaml_atomic(paths.progress, progress)
    log.info(
        "rewound to the start of part %d; parts %d to %d will be generated again",
        from_part,
        from_part,
        done,
    )


def _notes_before(chronicle: Chronicle, from_part: int) -> str:
    """The generator notes of the parts before from_part (their lines start with 'part N:')."""
    notes = (chronicle.generator or {}).get("notes", "")
    kept = []
    for line in notes.splitlines():
        match = _PART_NOTE.match(line)
        if match is None or int(match.group(1)) < from_part:
            kept.append(line)
    return "\n".join(kept).strip()


def _check_settings(progress: GenerationProgress, request: GenerationRequest, allow: bool) -> None:
    """Refuse to continue with a model or prompt other than the one the last part used."""
    if not progress.parts or allow:
        return
    last = progress.parts[-1]
    changed = []
    for spec in STAGES:
        model = getattr(request.generation.models, spec.model_key)
        if last.models.get(spec.name) != model:
            changed.append(f"{spec.name} model {last.models.get(spec.name)} -> {model}")
        if last.prompt_sha256.get(spec.name) != prompt_fingerprint(spec):
            changed.append(f"{spec.name} prompt changed")
    if changed:
        raise GenerationError(
            "the settings differ from the last part ("
            + "; ".join(changed)
            + "). Continue with --allow-mixed-settings, or regenerate from an earlier part with "
            "--redo-from N."
        )


def _announce_complete(progress: GenerationProgress, chronicle: Chronicle | None) -> None:
    entries = len(chronicle.entries) if chronicle else 0
    log.info(
        "the story is complete: all %d part(s) of the source document are in the chronicle "
        "(%d entries)",
        len(progress.parts),
        entries,
    )


def run_generator(
    project_dir: str | Path,
    runner: StageRunner,
    now: Callable[[], datetime] = utc_now,
    *,
    redo_from: int | None = None,
    allow_mixed_settings: bool = False,
) -> RunResult:
    """Run one part on a project folder. Appends it to chronicle.yaml and records the progress."""
    paths = resolve_project_paths(project_dir)
    request = _load_request(paths.generation_request)

    source_path = paths.root / request.source.document_path
    source_text = read_source(source_path)
    log.info("source read: %s (%d characters)", source_path.name, len(source_text))
    source_text = _from_start_marker(source_text, request.source.start_marker, source_path.name)

    progress = _load_progress(paths, request, source_text)
    if redo_from is not None:
        _rewind(paths, progress, redo_from)
    _check_chronicle_matches(paths, progress)

    if progress.complete or is_exhausted(source_text, progress.source_offset):
        progress.complete = True
        if progress.parts:
            save_yaml_atomic(paths.progress, progress)
        _announce_complete(progress, _load_chronicle(paths.chronicle))
        return RunResult(complete=True, parts_run=0, chronicle=None)

    _check_settings(progress, request, allow_mixed_settings)
    # Read and validated before any AI call, so a broken hand edit costs nothing.
    existing = _load_chronicle(paths.chronicle)

    part = len(progress.parts) + 1
    start = progress.source_offset
    end = next_part_end(source_text, start, request.generation.batch_source_chars)
    part_text = source_text[start:end].strip()
    log.info(
        "part %d: source characters %d to %d of %d",
        part,
        start,
        end,
        len(source_text),
    )

    so_far = StorySoFar(
        summary=progress.running_summary,
        previous_plan=progress.previous_plan,
        recent_texts=list(progress.recent_texts),
    )
    payloads: dict[str, BaseModel] = {}
    usage: list[UsageRecord] = []
    for number, spec in enumerate(STAGES, start=1):
        log.info("")
        log.info(
            "--- part %d, stage %d of %d: %s started ---",
            part,
            number,
            len(STAGES),
            spec.name,
        )
        cache_path = part_cache_path(paths.root, part, spec.name)
        cached = load_cache(cache_path, spec)
        if cached is not None:
            log.info("stage %s: cache hit (%s), AI call skipped", spec.name, cache_path.name)
            payloads[spec.name] = cached
            continue

        model = getattr(request.generation.models, spec.model_key)
        user_input = build_stage_input(spec, request, part_text, payloads, part, so_far)
        log.info("stage %s: cache miss, AI call with model %s", spec.name, model)
        log_verbose(
            f"stage {spec.name}: input {len(user_input)} characters, prompt {spec.prompt_path.name}"
        )

        result = runner.run_stage(spec, user_input, model)
        if result.usage:
            # Recorded before the cache is written, so a call that is paid for is never lost.
            record = make_record(now(), part, spec.name, result.model, result.usage)
            append_usage(paths.usage, record)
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

    blog = cast(BlogGeneration, payloads["blog_generation"])
    chronicle = validate_chronicle(merge_part(existing, request, blog, part, now()))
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
            summary_before=so_far.summary,
            plan_before=so_far.previous_plan,
            recent_before=so_far.recent_texts,
            models=request.generation.models.model_dump(),
            prompt_sha256={spec.name: prompt_fingerprint(spec) for spec in STAGES},
            generated_at=now(),
        )
    )
    progress.source_offset = end
    progress.running_summary = analysis.running_summary
    progress.previous_plan = plan.model_dump(mode="json")
    progress.recent_texts = [entry.text for entry in chronicle.entries[-RECENT_TEXTS:]]
    progress.complete = is_exhausted(source_text, end)
    save_yaml_atomic(paths.progress, progress)
    log.info("progress saved: part %d done, source offset %d", part, end)

    if progress.complete:
        _announce_complete(progress, chronicle)
    run_totals = totals(usage)
    if usage:
        log.info(
            "AI usage of this run: %d requests, %d input tokens, %d output tokens, "
            "estimated %s USD (see %s)",
            run_totals["requests"],
            run_totals["input_tokens"],
            run_totals["output_tokens"],
            run_totals["estimated_usd"] if run_totals["estimated_usd"] is not None else "unknown",
            paths.usage.name,
        )
    return RunResult(
        complete=progress.complete, parts_run=1, chronicle=chronicle, usage=usage
    )
