"""Deterministic checks on the assembled chronicle, run before anything is written (design §5.6).

The checks are the Story Chronicle rules (requirements §7.2), enforced by the Chronicle model.
A failure is a GenerationError that names the entry, so no half-valid chronicle is written (ERR-3).
"""

from pydantic import ValidationError as PydanticValidationError

from microblogger.common.errors import GenerationError
from microblogger.common.models import Chronicle


def validate_chronicle(data: dict) -> Chronicle:
    try:
        return Chronicle.model_validate(data)
    except PydanticValidationError as exc:
        problems = []
        for item in exc.errors():
            message = item["msg"]
            if message.startswith("Value error, "):
                message = message[len("Value error, ") :]
            problems.append(message)
        raise GenerationError("generated chronicle is not valid: " + "; ".join(problems)) from exc
