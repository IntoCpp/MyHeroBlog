"""Deterministic checks on the assembled chronicle, run before anything is written (design §5.6).

The checks are the Story Chronicle rules (requirements §7.2), enforced by the Chronicle model.
A failure is a GenerationError that names the entry, so no half-valid chronicle is written (ERR-3).
"""

from typing import Any

from pydantic import ValidationError as PydanticValidationError

from microblogger.common.errors import GenerationError
from microblogger.common.files import error_message
from microblogger.common.models import Chronicle


def validate_chronicle(data: dict[str, Any]) -> Chronicle:
    try:
        return Chronicle.model_validate(data)
    except PydanticValidationError as exc:
        problems = "; ".join(error_message(item) for item in exc.errors())
        raise GenerationError(f"generated chronicle is not valid: {problems}") from exc
