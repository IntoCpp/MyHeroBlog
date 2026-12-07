"""The boundary between the pipeline and the AI provider (design §5.4).

OpenAIStageRunner is the only module that imports the OpenAI Agents SDK. Provider errors are
turned into GenerationError messages that do not repeat the provider's text, so no secret can
reach the logs (NFR-5).
"""

import hashlib
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Protocol

from agents import Agent, ModelSettings, Runner
from openai import APIConnectionError, APITimeoutError, AuthenticationError, RateLimitError
from pydantic import BaseModel

from microblogger.common.errors import FileMissingError, GenerationError
from microblogger.common.logging_setup import LOGGER_NAME, log_verbose
from microblogger.generator.stages import StageSpec

log = logging.getLogger(f"{LOGGER_NAME}.generator")

API_KEY_VARIABLE = "OPENAI_API_KEY"
TEMPERATURE = 0.4  # one setting for all stages in Phase 5; recorded with every call
MAX_OUTPUT_TOKENS = 4000
TOOLS: list[Any] = []  # no tools in Phase 5; web research is deferred (requirements SG-22)

_KNOWN_PROVIDER_ERRORS = (AuthenticationError, RateLimitError, APIConnectionError, APITimeoutError)
_DETAIL_LIMIT = 1000  # characters of the SDK's message kept in the log
_PROMPT_HASH_LENGTH = 12  # enough to tell prompt versions apart in a cache file


@dataclass(frozen=True)
class StageResult:
    """What one AI call returns: the parsed payload plus the model and settings used (SG-12)."""

    payload: BaseModel
    model: str
    parameters: dict[str, Any] = field(default_factory=dict)


class StageRunner(Protocol):
    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult: ...


def _prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:_PROMPT_HASH_LENGTH]


def _error_detail(exc: Exception) -> str:
    """The exception's message on one line, shortened to keep the log readable."""
    text = " ".join(str(exc).split()) or "(no message)"
    return text if len(text) <= _DETAIL_LIMIT else text[:_DETAIL_LIMIT] + "..."


def _provider_message(exc: Exception) -> str:
    """A readable reason for a provider failure. The provider's own text is not repeated."""
    if isinstance(exc, AuthenticationError):
        return f"the AI provider rejected the API key; check {API_KEY_VARIABLE} in .env"
    if isinstance(exc, RateLimitError):
        return "the AI provider's rate limit or quota was reached; try again later"
    if isinstance(exc, (APIConnectionError, APITimeoutError)):
        return "the AI provider could not be reached (network problem or timeout); try again"
    return f"the AI call failed ({type(exc).__name__}); see generator.log for the error class"


class OpenAIStageRunner:
    """Runs one stage as one agent call with a structured output (design §5.4)."""

    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult:
        if not os.environ.get(API_KEY_VARIABLE):
            raise GenerationError(
                f"stage '{spec.name}' needs an AI call, but {API_KEY_VARIABLE} is not set. "
                "Add it to .env (or the environment), or run again with cache files present."
            )
        if not spec.prompt_path.is_file():
            raise FileMissingError(f"prompt file not found: {spec.prompt_path}")

        instructions = spec.prompt_path.read_text(encoding="utf-8")
        settings = ModelSettings(temperature=TEMPERATURE, max_tokens=MAX_OUTPUT_TOKENS)
        agent = Agent(
            name=f"microblogger-{spec.name}",
            instructions=instructions,
            model=model,
            output_type=spec.payload_model,
            model_settings=settings,
            tools=TOOLS,
        )
        log_verbose(
            f"stage {spec.name}: agent built with model {model}, "
            f"output {spec.payload_model.__name__}"
        )

        try:
            result = Runner.run_sync(agent, user_input)
        except Exception as exc:  # the SDK raises many unrelated types; each becomes a stated error
            reason = _provider_message(exc)
            log.error("stage %s: %s", spec.name, reason)
            if not isinstance(exc, _KNOWN_PROVIDER_ERRORS):
                # Unrecognised errors: the log keeps the class and the SDK's message, which
                # for output errors says what did not parse. Provider auth text is never logged.
                log.error("stage %s: %s: %s", spec.name, type(exc).__name__, _error_detail(exc))
            raise GenerationError(f"stage '{spec.name}' failed: {reason}") from exc

        payload = result.final_output
        if not isinstance(payload, spec.payload_model):
            raise GenerationError(
                f"stage '{spec.name}' returned a result that is not a {spec.payload_model.__name__}"
            )

        parameters: dict[str, Any] = {
            "temperature": TEMPERATURE,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "tools": [],
            "prompt_file": spec.prompt_path.name,
            "prompt_sha256": _prompt_hash(instructions),
        }
        return StageResult(payload=payload, model=model, parameters=parameters)
