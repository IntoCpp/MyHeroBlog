"""The three generator stages, their output (payload) models, and their prompt files.

Design §5.3 and requirements SG-24. Each stage has its own prompt file and model setting.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from microblogger.common.models import ChronicleEntry, Duration

# src/microblogger/generator/stages.py -> repository root -> prompts/
PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"


class ChapterSummary(BaseModel):
    title: str = ""
    events: list[str] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    relationships: list[str] = Field(default_factory=list)


class ChapterAnalysis(BaseModel):
    """Stage 1 output: significant events and a running summary (SG-19)."""

    chapters: list[ChapterSummary] = Field(default_factory=list)
    running_summary: str = ""


class PlannedPost(BaseModel):
    slot_index: int = Field(ge=0)
    publish_after: Duration
    event_refs: list[str] = Field(default_factory=list)
    in_story_time: str | None = None


class StoryPlan(BaseModel):
    """Stage 2 output: how many posts, when, and what each covers (SG-9, SG-15)."""

    planned_posts: list[PlannedPost] = Field(default_factory=list)
    shortfall_notes: list[str] = Field(default_factory=list)


class BlogGeneration(BaseModel):
    """Stage 3 output: the posts that become the Story Chronicle entries."""

    entries: list[ChronicleEntry] = Field(default_factory=list)
    generator_notes: str = ""


@dataclass(frozen=True)
class StageSpec:
    name: str
    payload_model: type[BaseModel]
    model_key: str
    prompt_file: str

    @property
    def prompt_path(self) -> Path:
        return PROMPTS_DIR / self.prompt_file


def prompt_fingerprint(spec: StageSpec) -> str:
    """Short hash of the stage's prompt text. It changes when the prompt changes, so a part can
    be checked against the prompt it was made with (the mixed-settings guard). No AI call."""
    if not spec.prompt_path.is_file():
        return "missing"
    text = spec.prompt_path.read_text(encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


STAGES: tuple[StageSpec, ...] = (
    StageSpec("chapter_analysis", ChapterAnalysis, "chapter_analysis", "chapter_analysis.md"),
    StageSpec("story_planning", StoryPlan, "story_planning", "story_planning.md"),
    StageSpec("blog_generation", BlogGeneration, "blog_generation", "blog_generation.md"),
)
