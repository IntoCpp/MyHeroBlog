"""The generator stages, their output (payload) models, and their prompt files.

Design §5.3, §16.3 and requirements SG-24, MC-13. Each stage has its own prompt file and model
setting. Stage 4 (interactions) runs only in MM mode.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from microblogger.common.models import Duration, StoryMode

# src/microblogger/generator/stages.py -> repository root -> prompts/
PROMPTS_DIR = Path(__file__).resolve().parents[3] / "prompts"


class ChapterSummary(BaseModel):
    title: str = ""
    events: list[str] = Field(default_factory=list)
    characters: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    relationships: list[str] = Field(default_factory=list)


class KnowledgeUpdate(BaseModel):
    """A blogger character learns that another exists, or their relationship changes (MC-9)."""

    character: str  # id of the character who learns
    knows: str  # id of the character learned about
    relationship: str = ""  # for example "ally: fought side by side at the convent"
    how: str = ""  # meeting, briefing, rumour, letter...


class Whereabouts(BaseModel):
    """Where a blogger character is at the end of the part, and with which blogger characters."""

    character: str
    location: str = ""
    with_characters: list[str] = Field(default_factory=list)


class ChapterAnalysis(BaseModel):
    """Stage 1 output: significant events, a running summary (SG-19), and who knows whom."""

    chapters: list[ChapterSummary] = Field(default_factory=list)
    running_summary: str = ""
    knowledge: list[KnowledgeUpdate] = Field(default_factory=list)
    whereabouts: list[Whereabouts] = Field(default_factory=list)


class PlannedPost(BaseModel):
    slot_index: int = Field(ge=0)
    character: str = ""  # id of the blogger character who writes the post
    publish_after: Duration
    event_refs: list[str] = Field(default_factory=list)
    in_story_time: str | None = None


class StoryPlan(BaseModel):
    """Stage 2 output: how many posts, when, and what each covers (SG-9, SG-15)."""

    planned_posts: list[PlannedPost] = Field(default_factory=list)
    shortfall_notes: list[str] = Field(default_factory=list)


class BlogPost(BaseModel):
    """One post written by stage 3. The tool gives it its final id and offset."""

    entry_id: str = Field(min_length=1)
    character: str = ""
    publish_after: Duration
    text: str = Field(min_length=1)
    in_story_time: str | None = None
    notes: str | None = None


class BlogGeneration(BaseModel):
    """Stage 3 output: the posts that become the Story Chronicle entries."""

    entries: list[BlogPost] = Field(default_factory=list)
    generator_notes: str = ""


class Interaction(BaseModel):
    """One reaction returned by stage 4. The tool checks it and sets its offset (design §16.3)."""

    id: str = Field(min_length=1)  # "i-1", "i-2"... ; a reply may target an earlier one
    kind: Literal["like", "reply", "quote", "repost", "follow", "unfollow"]
    character: str  # who reacts
    target: str = ""  # post or reply id; for follow and unfollow, a character id
    after: str = ""  # follow and unfollow: the post they come after (optional)
    text: str = ""  # reply and quote only
    reason: str = ""


class InteractionPlan(BaseModel):
    """Stage 4 output: the reactions of the part (MC-13)."""

    interactions: list[Interaction] = Field(default_factory=list)
    notes: str = ""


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
    StageSpec("interactions", InteractionPlan, "interactions", "interactions.md"),
)


def stages_for(mode: StoryMode) -> tuple[StageSpec, ...]:
    """The stages a part runs: stage 4 only in MM mode (MC-13)."""
    return STAGES if mode == "MM" else STAGES[:3]
