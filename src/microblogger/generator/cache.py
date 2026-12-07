"""Generator cache files: cache-<stage>.yaml (SG-19, SG-25, SG-26, requirements §7.5).

A valid cache file replaces the AI call for its stage. An invalid one stops the run with a
message that says how to recover; it is never overwritten or deleted automatically.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from microblogger.common.errors import GenerationError, MicroBloggerError
from microblogger.common.files import (
    error_location,
    error_message,
    load_yaml,
    save_yaml_atomic,
)
from microblogger.common.models import CacheFile
from microblogger.generator.stages import StageSpec


def load_cache(path: Path, spec: StageSpec) -> BaseModel | None:
    """Return the stage payload from a valid cache file, or None if there is no file."""
    if not path.exists():
        return None
    try:
        cache = load_yaml(path, CacheFile)
    except MicroBloggerError as exc:
        raise GenerationError(
            f"cache file {path.name} is invalid ({exc}). This is a blocker: delete {path.name} "
            f"to run stage '{spec.name}' again."
        ) from exc
    if cache.stage != spec.name:
        raise GenerationError(
            f"cache file {path.name} holds stage '{cache.stage}', not '{spec.name}'. "
            f"This is a blocker: delete {path.name} to run stage '{spec.name}' again."
        )
    try:
        return spec.payload_model.model_validate(cache.payload)
    except PydanticValidationError as exc:
        first = exc.errors()[0]
        location = error_location(first, "(payload)")
        raise GenerationError(
            f"cache file {path.name} has an invalid payload at '{location}': "
            f"{error_message(first)}. "
            f"This is a blocker: delete {path.name} to run stage '{spec.name}' again."
        ) from exc


def write_cache(
    path: Path,
    spec: StageSpec,
    payload: BaseModel,
    model: str,
    parameters: dict[str, Any],
    generated_at: datetime,
) -> None:
    """Save the AI result for a stage. Called only after a successful AI call (SG-25)."""
    cache = CacheFile(
        schema_version=1,
        stage=spec.name,
        model=model,
        parameters=parameters,
        generated_at=generated_at,
        payload=payload.model_dump(mode="json"),
    )
    save_yaml_atomic(path, cache)
