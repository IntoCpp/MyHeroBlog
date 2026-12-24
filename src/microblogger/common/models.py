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
    """Base for top-level files that carry schema_version 1."""

    schema_version: Literal[1]


class _ContractV2(BaseModel):
    """Base for the files changed by revision 4 (multi-character blogging): schema_version 2."""

    schema_version: Literal[2]


# --- Project Configuration, story part (project.yaml) ------------------------------------
# Revision 4 merged the Generation Request into project.yaml. These sections keep their names.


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


ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
StoryMode = Literal["SS", "SM", "MM"]
InteractionLevel = Literal["low", "normal", "high"]
DEFAULT_SERVICE_URL = "https://bsky.social"


def _check_env_name(value: str) -> str:
    # The message deliberately does not repeat the value: a mistyped secret must not reach the logs.
    if not ENV_NAME.match(value):
        raise ValueError(
            "must be the name of an environment variable (letters, digits and underscores); "
            "put the value in the environment or in .env, not in project.yaml"
        )
    return value


class CharacterConfig(BaseModel):
    """One blogger character: who they are, and the names of their account variables (MC-6)."""

    # Pydantic error text would otherwise repeat the rejected input, which could be a password.
    model_config = ConfigDict(hide_input_in_errors=True)

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    identity: str = ""
    perspective: str = "first_person"
    handle_env: str = Field(min_length=1)
    app_password_env: str = Field(min_length=1)
    service_url: str = DEFAULT_SERVICE_URL
    # A label. When it differs from the one stored in the chronicle, the character is regenerated
    # once (MC-21). The tool never writes it back.
    regenerate: str | None = None
    # What this character knows before the source begins: other character id -> relationship.
    knows_at_start: dict[str, str] = Field(default_factory=dict)
    # False: the character is treated as not listed (MC-35), except by the delete run, which
    # also deletes its earlier posts. Its settings stay in the file.
    enabled: bool = True

    @field_validator("id")
    @classmethod
    def _id_is_url_safe(cls, value: str) -> str:
        if not URL_SAFE_ID.match(value):
            raise ValueError(f"'{value}' is not URL-safe; use letters, digits, '-' or '_'")
        return value

    @field_validator("handle_env", "app_password_env")
    @classmethod
    def _is_variable_name(cls, value: str) -> str:
        return _check_env_name(value)

    @field_validator("regenerate", mode="before")
    @classmethod
    def _label_is_text(cls, value: Any) -> Any:
        # YAML reads 1 or 2026-12-18 as a number or a date; the label is compared as text.
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def account_key(self) -> tuple[str, str, str]:
        """The account settings. Two characters with the same key share one account."""
        return (self.handle_env, self.app_password_env, self.service_url)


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


LANGUAGE_SOURCE = "source"  # content.language: write in the language of the source (SG-27)


class ContentInfo(BaseModel):
    language: str = "en"
    writing_style: str = ""
    guidelines: list[str] = Field(default_factory=list)
    max_post_length: int = Field(default=300, ge=1)
    # Room kept for the SM name prefix and the MM handles, which are added at publish time.
    # The generator asks for posts of at most max_post_length - link_buffer characters (MC-11).
    link_buffer: int = Field(default=50, ge=0)

    @model_validator(mode="after")
    def _buffer_leaves_room(self) -> "ContentInfo":
        if self.link_buffer >= self.max_post_length:
            raise ValueError("content.link_buffer must be smaller than content.max_post_length")
        return self

    @property
    def generation_length(self) -> int:
        """The length the generator asks for: max_post_length - link_buffer."""
        return self.max_post_length - self.link_buffer


class StageModels(BaseModel):
    chapter_analysis: str = Field(default=DEFAULT_MODEL, min_length=1)
    story_planning: str = Field(default=DEFAULT_MODEL, min_length=1)
    blog_generation: str = Field(default=DEFAULT_MODEL, min_length=1)
    interactions: str = Field(default=DEFAULT_MODEL, min_length=1)


class GenerationInfo(BaseModel):
    models: StageModels = Field(default_factory=StageModels)
    allow_research: bool = False
    # One run of mb-generate writes one part. The part's source text is cut at a paragraph break
    # within batch_source_chars; batch_entries is the post count the model is asked to plan for.
    batch_entries: int = Field(default=20, ge=1)
    batch_source_chars: int = Field(default=20000, ge=1000)


# --- Story Chronicle (chronicle.yaml) --------------------------------------------------

EntryKind = Literal["post", "reply", "quote", "repost", "like", "follow", "unfollow"]
TEXT_KINDS = ("post", "reply", "quote")  # kinds that carry a text
TARGET_KINDS = ("reply", "quote", "repost", "like")  # kinds that point to an earlier entry
CHARACTER_TARGET_KINDS = ("follow", "unfollow")  # kinds that point to a character
LINKED_KINDS = ("reply", "quote", "repost", "like", "follow", "unfollow")  # MM mode only


class ChronicleStory(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)


class ChronicleCharacter(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)


class ChronicleContent(BaseModel):
    language: str = "en"
    max_post_length: int | None = Field(default=None, ge=1)


class ChronicleEntry(BaseModel):
    entry_id: str = Field(min_length=1)
    character: str = Field(min_length=1)
    kind: EntryKind = "post"
    publish_after: Duration
    text: str | None = None
    target: str | None = None  # entry_id of the entry a reaction points to
    target_character: str | None = None  # character id of a follow or unfollow
    in_story_time: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _fields_match_kind(self) -> "ChronicleEntry":
        if self.kind in TEXT_KINDS and not (self.text or "").strip():
            raise ValueError(f"entry '{self.entry_id}' is a {self.kind} and needs a text")
        if self.kind not in TEXT_KINDS and self.text:
            raise ValueError(f"entry '{self.entry_id}' is a {self.kind}; it has no text")
        if self.kind in TARGET_KINDS and not self.target:
            raise ValueError(f"entry '{self.entry_id}' is a {self.kind} and needs a target")
        if self.kind in CHARACTER_TARGET_KINDS and not self.target_character:
            raise ValueError(
                f"entry '{self.entry_id}' is a {self.kind} and needs a target_character"
            )
        return self


class Chronicle(_ContractV2):
    story: ChronicleStory
    story_mode: StoryMode = "SS"
    characters: list[ChronicleCharacter] = Field(default_factory=list)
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
        _check_characters(self.entries, self.characters)
        _check_targets(self.entries)
        return self

    def character_name(self, character_id: str) -> str:
        """The name of a character listed in the chronicle, or the id when it is not listed."""
        for character in self.characters:
            if character.id == character_id:
                return character.name
        return character_id

    def suggested_check_interval(self) -> int | None:
        """generator.suggested_check_interval in minutes (SG-28), or None for a chronicle made
        before revision 5 or a hand-edited invalid value."""
        value = (self.generator or {}).get("suggested_check_interval")
        return value if isinstance(value, int) and value > 0 else None

    def regenerated_labels(self) -> dict[str, str]:
        """The last regenerate label used for each character (generator.regenerated, MC-21)."""
        labels = (self.generator or {}).get("regenerated") or {}
        return {str(key): str(value) for key, value in labels.items()}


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
        if entry.text is not None and len(entry.text) > limit:
            raise ValueError(
                f"entry '{entry.entry_id}' has {len(entry.text)} characters; the limit is {limit}"
            )


def _check_characters(entries: list[ChronicleEntry], characters: list[ChronicleCharacter]) -> None:
    """Every entry's character, and every follow target, is listed in the chronicle."""
    ids = [character.id for character in characters]
    if len(set(ids)) != len(ids):
        raise ValueError("the chronicle lists a character id twice")
    known = set(ids)
    for entry in entries:
        if entry.character not in known:
            raise ValueError(
                f"entry '{entry.entry_id}' has character '{entry.character}', which is not in "
                "the chronicle's characters list"
            )
        if entry.target_character is not None:
            if entry.target_character not in known:
                raise ValueError(
                    f"entry '{entry.entry_id}' targets character '{entry.target_character}', "
                    "which is not in the chronicle's characters list"
                )
            if entry.target_character == entry.character:
                raise ValueError(f"entry '{entry.entry_id}' targets its own character")


def _check_targets(entries: list[ChronicleEntry]) -> None:
    """A reaction points to an earlier entry that has a text, written by another character."""
    seen: dict[str, ChronicleEntry] = {}
    for entry in entries:
        if entry.target is not None:
            target = seen.get(entry.target)
            if target is None:
                raise ValueError(
                    f"entry '{entry.entry_id}' targets '{entry.target}', which is not an earlier "
                    "entry of the chronicle"
                )
            if target.kind not in TEXT_KINDS:
                raise ValueError(
                    f"entry '{entry.entry_id}' targets '{entry.target}', a {target.kind}; only "
                    "posts, replies and quotes can be targets"
                )
            if target.character == entry.character:
                raise ValueError(
                    f"entry '{entry.entry_id}' reacts to '{entry.target}', a post of the same "
                    "character"
                )
        seen[entry.entry_id] = entry


# --- Project Configuration, publishing part (project.yaml) --------------------------------


DEFAULT_CATCH_UP_AFTER = timedelta(minutes=30)
DEFAULT_CATCH_UP_SPACING = timedelta(minutes=10)


class PublishingConfig(BaseModel):
    origin: AwareDatetime | None = None
    dry_run: bool = False
    # An unpublished entry due longer ago than catch_up_after is missed; missed entries are
    # published one per catch_up_spacing until the story is on time again (BL-32).
    catch_up_after: Duration = DEFAULT_CATCH_UP_AFTER
    catch_up_spacing: Duration = DEFAULT_CATCH_UP_SPACING

    @field_validator("catch_up_after")
    @classmethod
    def _catch_up_after_at_least_a_minute(cls, value: timedelta) -> timedelta:
        if value < timedelta(minutes=1):
            raise ValueError("publishing.catch_up_after must be at least 1m")
        return value

    @field_validator("origin", mode="before")
    @classmethod
    def _empty_origin_is_missing(cls, value: Any) -> Any:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value


class ProjectConfig(_ContractV2):
    """project.yaml: every setting of a project (revision 4 merged the Generation Request in).

    Read only through common/project.py (load_project), which also applies the story-mode rules.
    """

    story_mode: StoryMode
    story: StoryInfo
    source: SourceInfo
    characters: list[CharacterConfig] = Field(min_length=1)
    interaction_level: InteractionLevel = "normal"
    schedule: ScheduleInfo
    content: ContentInfo = Field(default_factory=ContentInfo)
    generation: GenerationInfo = Field(default_factory=GenerationInfo)
    platform: str = "bluesky"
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

    def character(self, character_id: str) -> CharacterConfig | None:
        for character in self.characters:
            if character.id == character_id:
                return character
        return None

    @property
    def character_ids(self) -> list[str]:
        return [character.id for character in self.characters]

    @property
    def enabled_characters(self) -> list[CharacterConfig]:
        return [character for character in self.characters if character.enabled]

    def enabled_only(self) -> "ProjectConfig":
        """This configuration with the disabled characters left out (MC-35).

        Generation, publishing and the connection test work on this view, so a disabled
        character is treated exactly like one that is not listed. The delete run uses the full
        configuration.
        """
        return self.model_copy(update={"characters": self.enabled_characters})


# --- Publication Ledger (publication-ledger.yaml) ---------------------------------------

LedgerStatus = Literal["unpublished", "published", "failed"]


class LedgerEntry(BaseModel):
    status: LedgerStatus = "unpublished"
    published_at: AwareDatetime | None = None
    platform: str | None = None
    character: str | None = None
    # Post, reply, quote: the post URI. Like, repost, follow: the URI of that record.
    platform_post_id: str | None = None
    # The content id of a post. Replies, quotes, likes and reposts that point to it need it.
    platform_post_cid: str | None = None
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
    stage: Literal["chapter_analysis", "story_planning", "blog_generation", "interactions"]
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
    # Offset where the part starts in the chronicle. Entries at or after it belong to this part
    # or a later one; --redo-from and the crash repair cut the chronicle here (design §16.2).
    offset_base: Duration = timedelta(0)
    # Who knew whom, and who followed whom, before the part (generator/knowledge.py).
    knowledge_before: dict[str, dict[str, str]] = Field(default_factory=dict)
    following_before: dict[str, list[str]] = Field(default_factory=dict)
    unfollowed_before: dict[str, list[str]] = Field(default_factory=dict)
    # The blogger characters of this part.
    characters: list[str] = Field(default_factory=list)
    entry_id_before: str | None = None
    summary_before: str = ""
    plan_before: dict[str, Any] | None = None
    recent_before: list[str] = Field(default_factory=list)
    models: dict[str, str] = Field(default_factory=dict)
    prompt_sha256: dict[str, str] = Field(default_factory=dict)
    generated_at: AwareDatetime


class RegenerationState(BaseModel):
    """A character being regenerated part by part (MC-21, MC-22)."""

    character: str = Field(min_length=1)
    label: str = Field(min_length=1)
    next_part: int = Field(default=1, ge=1)
    # Carried from one regenerated part to the next: what the character knows (known -> relation)
    # and whom they follow, and the same seen from the others (knower -> relation, followers).
    knowledge: dict[str, str] = Field(default_factory=dict)
    following: list[str] = Field(default_factory=list)
    known_by: dict[str, str] = Field(default_factory=dict)
    followers: list[str] = Field(default_factory=list)
    unfollowed: list[str] = Field(default_factory=list)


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
    # Who knows whom (knower -> known -> relationship) and who follows whom, after the last part.
    knowledge: dict[str, dict[str, str]] = Field(default_factory=dict)
    following: dict[str, list[str]] = Field(default_factory=dict)
    # Pairs (follower -> followed) that the story unfollowed on purpose; no automatic re-follow.
    unfollowed: dict[str, list[str]] = Field(default_factory=dict)
    regenerations: list[RegenerationState] = Field(default_factory=list)


# --- Generation usage (generation-usage.yaml) --------------------------------------------


class UsageRecord(BaseModel):
    """Token use of one AI call. estimated_usd is None when the model has no price in the price
    file (ongoing_blog/prices.yaml)."""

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


# --- Operator price file (ongoing_blog/prices.yaml, SG-29) --------------------------------


class ModelPrice(BaseModel):
    input_per_million: float = Field(ge=0)
    output_per_million: float = Field(ge=0)


class PriceFile(_Contract):
    """USD per million tokens, per model. Estimates only; the provider's invoice is the
    reference. Not committed (ongoing_blog/ is git-ignored)."""

    models: dict[str, ModelPrice] = Field(default_factory=dict)
