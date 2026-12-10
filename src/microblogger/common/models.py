"""Pydantic models for the file contracts in requirements §7.

Unknown fields are ignored, so the schema can grow without breaking older readers (§7 conventions).
Durations are read from strings such as "12h" and written back in the same form.
"""

import re
from datetime import timedelta
from itertools import pairwise
from pathlib import PurePath
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from microblogger.common.durations import format_duration, parse_duration


def _coerce_duration(value: Any) -> timedelta:
    if isinstance(value, timedelta):
        return value
    if isinstance(value, str):
        return parse_duration(value)
    raise ValueError("duration must be a string such as 0s, 12h or 1d")


# The JSON schema says "0s", "12h" etc. The default timedelta schema is ISO 8601 ("PT12H"), which
# the AI model was seen to return, so the schema is overridden. The parser accepts only the
# project form.
Duration = Annotated[
    timedelta,
    BeforeValidator(_coerce_duration),
    PlainSerializer(format_duration, return_type=str, when_used="json"),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": r"^\d+[smhd]$",
            "description": (
                "Whole number with unit s, m, h or d, for example 0s, 30m, 12h, 1d. Not ISO 8601."
            ),
        }
    ),
]

URL_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
SUPPORTED_SOURCE_SUFFIXES = (".txt", ".epub")
SUPPORTED_PLATFORMS = ("bluesky",)
DEFAULT_MODEL = "gpt-4o"


class _Contract(BaseModel):
    """Base for top-level files. Every file carries schema_version 1 in Phase 1."""

    schema_version: Literal[1]


# --- Generation Request (generation-request.yaml) ---------------------------------------


class StoryInfo(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str | None = None

    @field_validator("id")
    @classmethod
    def _id_is_url_safe(cls, value: str) -> str:
        if not URL_SAFE_ID.match(value):
            raise ValueError(f"'{value}' is not URL-safe; use letters, digits, '-' or '_'")
        return value


class SourceInfo(BaseModel):
    document_path: str = Field(min_length=1)
    # Optional. The story starts at the first occurrence of this text; everything before it
    # (imprint, preface, table of contents) is left out of the source the generator reads.
    start_marker: str | None = Field(default=None, min_length=1)

    @field_validator("document_path")
    @classmethod
    def _supported_extension(cls, value: str) -> str:
        if PurePath(value).suffix.lower() not in SUPPORTED_SOURCE_SUFFIXES:
            raise ValueError(
                f"unsupported source format '{value}'; the file must end in .txt or .epub"
            )
        return value


class CharacterInfo(BaseModel):
    name: str = Field(min_length=1)
    identity: str = ""
    perspective: str = "first_person"


class ScheduleInfo(BaseModel):
    timezone: str = "UTC"
    frequency: Duration | None = None
    max_posts_per_calendar_day: int | None = Field(default=None, ge=1)
    allowed_hours: list[int] | None = None

    @field_validator("allowed_hours")
    @classmethod
    def _hours_in_range(cls, value: list[int] | None) -> list[int] | None:
        if value is not None and any(not 0 <= hour <= 23 for hour in value):
            raise ValueError("allowed_hours values must be between 0 and 23")
        return value

    @model_validator(mode="after")
    def _has_a_constraint(self) -> "ScheduleInfo":
        if self.frequency is None and self.max_posts_per_calendar_day is None:
            raise ValueError("at least one of frequency or max_posts_per_calendar_day is required")
        return self


class ContentInfo(BaseModel):
    language: str = "en"
    writing_style: str = ""
    guidelines: list[str] = Field(default_factory=list)
    max_post_length: int = Field(default=300, ge=1)


class StageModels(BaseModel):
    chapter_analysis: str = Field(default=DEFAULT_MODEL, min_length=1)
    story_planning: str = Field(default=DEFAULT_MODEL, min_length=1)
    blog_generation: str = Field(default=DEFAULT_MODEL, min_length=1)


class GenerationInfo(BaseModel):
    models: StageModels = Field(default_factory=StageModels)
    allow_research: bool = False
    # One run of mb-generate writes one part. The part's source text is cut at a paragraph break
    # within batch_source_chars; batch_entries is the post count the model is asked to plan for.
    batch_entries: int = Field(default=20, ge=1)
    batch_source_chars: int = Field(default=20000, ge=1000)


class GenerationRequest(_Contract):
    story: StoryInfo
    source: SourceInfo
    character: CharacterInfo
    schedule: ScheduleInfo
    content: ContentInfo = Field(default_factory=ContentInfo)
    generation: GenerationInfo = Field(default_factory=GenerationInfo)


# --- Story Chronicle (chronicle.yaml) --------------------------------------------------


class ChronicleStory(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    character_name: str = Field(min_length=1)


class ChronicleContent(BaseModel):
    language: str = "en"
    max_post_length: int | None = Field(default=None, ge=1)


class ChronicleEntry(BaseModel):
    entry_id: str = Field(min_length=1)
    publish_after: Duration
    text: str = Field(min_length=1)
    in_story_time: str | None = None
    notes: str | None = None


class Chronicle(_Contract):
    story: ChronicleStory
    generated_at: AwareDatetime
    content: ChronicleContent = Field(default_factory=ChronicleContent)
    generator: dict[str, Any] | None = None
    entries: list[ChronicleEntry] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_entries(self) -> "Chronicle":
        if not self.entries:
            raise ValueError("the chronicle has no entries; a chronicle needs at least one")
        _check_unique_ids(self.entries)
        _check_offsets(self.entries)
        _check_lengths(self.entries, self.content.max_post_length)
        return self


def _check_unique_ids(entries: list[ChronicleEntry]) -> None:
    seen: set[str] = set()
    for entry in entries:
        if entry.entry_id in seen:
            raise ValueError(f"duplicate entry_id '{entry.entry_id}'")
        seen.add(entry.entry_id)


def _check_offsets(entries: list[ChronicleEntry]) -> None:
    """The first entry is at 0s and offsets never decrease in file order."""
    first = entries[0]
    if first.publish_after != timedelta(0):
        raise ValueError(f"the first entry '{first.entry_id}' must have publish_after 0s")
    for previous, current in pairwise(entries):
        if current.publish_after < previous.publish_after:
            raise ValueError(
                f"entry '{current.entry_id}' has an earlier publish_after than "
                f"'{previous.entry_id}'; offsets must not decrease in file order"
            )


def _check_lengths(entries: list[ChronicleEntry], limit: int | None) -> None:
    if limit is None:
        return
    for entry in entries:
        if len(entry.text) > limit:
            raise ValueError(
                f"entry '{entry.entry_id}' has {len(entry.text)} characters; the limit is {limit}"
            )


# --- Project Configuration (project.yaml) ----------------------------------------------


ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class AccountConfig(BaseModel):
    """Names of the environment variables that hold the credentials (never the values)."""

    # Pydantic error text would otherwise repeat the rejected input, which could be a password.
    model_config = ConfigDict(hide_input_in_errors=True)

    handle_env: str = Field(min_length=1)
    app_password_env: str = Field(min_length=1)
    service_url: str = "https://bsky.social"

    @field_validator("handle_env", "app_password_env")
    @classmethod
    def _is_variable_name(cls, value: str) -> str:
        # The message deliberately does not repeat the value: a mistyped secret must not reach
        # the logs.
        if not ENV_NAME.match(value):
            raise ValueError(
                "must be the name of an environment variable (letters, digits and underscores); "
                "put the value in the environment or in .env, not in project.yaml"
            )
        return value


class PublishingConfig(BaseModel):
    origin: AwareDatetime | None = None
    dry_run: bool = False

    @field_validator("origin", mode="before")
    @classmethod
    def _empty_origin_is_missing(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value


class ProjectConfig(_Contract):
    platform: str
    account: AccountConfig
    publishing: PublishingConfig = Field(default_factory=PublishingConfig)
    # True makes mb-blog write debug lines, as if -v were given (blogger/cli.py).
    verbose: bool = False
    # When on, mb-blog runs the next mb-generate part before publishing, if fewer than
    # continue_when_unpublished_below entries are still unpublished (blogger/cli.py).
    auto_continue: bool = False
    continue_when_unpublished_below: int = Field(default=5, ge=0)

    @field_validator("platform")
    @classmethod
    def _supported_platform(cls, value: str) -> str:
        if value not in SUPPORTED_PLATFORMS:
            supported = ", ".join(SUPPORTED_PLATFORMS)
            raise ValueError(
                f"unsupported platform '{value}'; Phase 1 supports only: {supported}"
            )
        return value


# --- Publication Ledger (publication-ledger.yaml) ---------------------------------------

LedgerStatus = Literal["unpublished", "published", "failed"]


class LedgerEntry(BaseModel):
    status: LedgerStatus = "unpublished"
    published_at: AwareDatetime | None = None
    platform: str | None = None
    platform_post_id: str | None = None
    # Set when --delete-posts removed the post from the platform. The entry stays "published",
    # so a publish run never posts it again.
    deleted_at: AwareDatetime | None = None
    attempts: int = Field(default=0, ge=0)
    last_error: str | None = None
    # True when the last failure was permanent. A later run then stops at this entry until the
    # operator fixes the cause and sets status back to unpublished (design §6.4).
    error_permanent: bool = False


class Ledger(_Contract):
    story_id: str = Field(min_length=1)
    time_adjustment: Duration = timedelta(0)
    entries: dict[str, LedgerEntry] = Field(default_factory=dict)


# --- Generator cache (cache-*.yaml) -----------------------------------------------------


class CacheFile(_Contract):
    stage: Literal["chapter_analysis", "story_planning", "blog_generation"]
    model: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    generated_at: AwareDatetime
    payload: dict[str, Any] = Field(default_factory=dict)


# --- Generation progress (generation-progress.yaml) -------------------------------------


class PartRecord(BaseModel):
    """One finished part. The *_before fields let --redo-from rewind to the start of this part."""

    part: int = Field(ge=1)
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    entries_added: int = Field(ge=0)
    entry_id_before: str | None = None
    summary_before: str = ""
    plan_before: dict[str, Any] | None = None
    recent_before: list[str] = Field(default_factory=list)
    models: dict[str, str] = Field(default_factory=dict)
    prompt_sha256: dict[str, str] = Field(default_factory=dict)
    generated_at: AwareDatetime


class GenerationProgress(_Contract):
    """Where the story generation stands. The source offset is the authority for resuming."""

    story_id: str = Field(min_length=1)
    source_sha256: str = Field(min_length=1)
    source_length: int = Field(ge=0)
    source_offset: int = Field(default=0, ge=0)
    complete: bool = False
    running_summary: str = ""
    previous_plan: dict[str, Any] | None = None
    recent_texts: list[str] = Field(default_factory=list)
    parts: list[PartRecord] = Field(default_factory=list)


# --- Generation usage (generation-usage.yaml) --------------------------------------------


class UsageRecord(BaseModel):
    """Token use of one AI call. estimated_usd is None when the model has no price in the code."""

    timestamp: AwareDatetime
    part: int = Field(ge=1)
    stage: str = Field(min_length=1)
    model: str = Field(min_length=1)
    requests: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_usd: float | None = None


class UsageFile(_Contract):
    records: list[UsageRecord] = Field(default_factory=list)
