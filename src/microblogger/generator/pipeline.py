"""The Story Generator pipeline (design §5.2).

request -> source text -> stage 1 -> stage 2 -> stage 3 -> validation -> chronicle.yaml

Each stage is either read from its cache file or produced by one AI call, whose result is
cached before the next stage starts. The chronicle is written last, and only if every stage
and every check succeeded (ERR-3).
"""

import json
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from microblogger.common.clock import utc_now
from microblogger.common.durations import format_duration
from microblogger.common.errors import GenerationError
from microblogger.common.files import load_yaml, resolve_project_paths, save_yaml_atomic
from microblogger.common.logging_setup import LOGGER_NAME, log_verbose
from microblogger.common.models import Chronicle, GenerationRequest
from microblogger.common.source import read_source
from microblogger.generator.agent_runner import StageRunner
from microblogger.generator.cache import load_cache, write_cache
from microblogger.generator.chronicle_builder import build_chronicle_data
from microblogger.generator.stages import STAGES, StageSpec
from microblogger.generator.validation import validate_chronicle

log = logging.getLogger(f"{LOGGER_NAME}.generator")


_NOT_SET = "not set"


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
    source_text: str,
    previous: dict[str, BaseModel],
) -> str:
    """Text sent to the model for one stage: the request, the source (stage 1), earlier output."""
    lines = _request_lines(request)
    if spec.name == "chapter_analysis":
        lines += ["", "Source text:", source_text]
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


def run_generator(
    project_dir: str | Path,
    runner: StageRunner,
    now: Callable[[], datetime] = utc_now,
) -> Chronicle:
    """Run the pipeline on one project folder and write chronicle.yaml. Returns the chronicle."""
    paths = resolve_project_paths(project_dir)
    request = _load_request(paths.generation_request)

    source_path = paths.root / request.source.document_path
    source_text = read_source(source_path)
    log.info("source read: %s (%d characters)", source_path.name, len(source_text))

    cache_paths = {
        "chapter_analysis": paths.cache_chapter_analysis,
        "story_planning": paths.cache_story_planning,
        "blog_generation": paths.cache_blog_generation,
    }

    payloads: dict[str, BaseModel] = {}
    for number, spec in enumerate(STAGES, start=1):
        log.info("")
        log.info("--- stage %d of %d: %s started ---", number, len(STAGES), spec.name)
        cache_path = cache_paths[spec.name]
        cached = load_cache(cache_path, spec)
        if cached is not None:
            log.info("stage %s: cache hit (%s), AI call skipped", spec.name, cache_path.name)
            payloads[spec.name] = cached
            continue

        model = getattr(request.generation.models, spec.model_key)
        user_input = build_stage_input(spec, request, source_text, payloads)
        log.info("stage %s: cache miss, AI call with model %s", spec.name, model)
        log_verbose(
            f"stage {spec.name}: input {len(user_input)} characters, prompt {spec.prompt_path.name}"
        )

        result = runner.run_stage(spec, user_input, model)
        write_cache(cache_path, spec, result.payload, result.model, result.parameters, now())
        log.info(
            "stage %s: done; model %s; settings %s; cache written (%s)",
            spec.name,
            result.model,
            result.parameters,
            cache_path.name,
        )
        payloads[spec.name] = result.payload

    blog = payloads["blog_generation"]
    chronicle = validate_chronicle(build_chronicle_data(request, blog, now()))
    save_yaml_atomic(paths.chronicle, chronicle)
    log.info("chronicle written: %d entries (%s)", len(chronicle.entries), paths.chronicle.name)
    return chronicle
