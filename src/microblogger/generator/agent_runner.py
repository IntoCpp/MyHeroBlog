"""The boundary between the pipeline and the AI provider (design §5.4).

Phase 2 defines the interface and a placeholder. The OpenAI implementation (OpenAIStageRunner)
is added in Phase 5. Until then, any stage without a cache file stops with a clear message.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from microblogger.common.errors import GenerationError
from microblogger.generator.stages import StageSpec


@dataclass(frozen=True)
class StageResult:
    """What one AI call returns: the parsed payload plus the model and settings used (SG-12)."""

    payload: BaseModel
    model: str
    parameters: dict[str, Any] = field(default_factory=dict)


class StageRunner(Protocol):
    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult: ...


class UnavailableRunner:
    """Placeholder used until the real AI runner exists (Phase 5)."""

    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult:
        raise GenerationError(
            f"stage '{spec.name}' needs an AI call, which is not available yet "
            "(added in Phase 5). Stages with a cache file still run without it."
        )
