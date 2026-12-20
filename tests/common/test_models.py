from datetime import timedelta
from pathlib import Path

import pytest
from conftest import project_data
from pydantic import ValidationError

from microblogger.common.models import (
    CacheFile,
    Chronicle,
    Ledger,
    ProjectConfig,
)

SAMPLE_FILES = Path(__file__).resolve().parents[1] / "fixtures" / "the_gift_of_the_magi"


def valid_request() -> dict:
    """The generation part of project.yaml, as a complete project (revision 4 merged the files)."""
    return project_data(
        "SS",
        schedule={"timezone": "UTC", "frequency": "12h", "allowed_hours": [8, 12, 18]},
        content={"language": "en", "max_post_length": 300},
        generation={"allow_research": False},
    )


def valid_chronicle(**overrides) -> dict:
    data = {
        "schema_version": 2,
        "story": {"id": "s", "title": "T"},
        "story_mode": "MM",
        "characters": [{"id": "della", "name": "Della"}, {"id": "jim", "name": "Jim"}],
        "generated_at": "2026-12-02T18:00:00Z",
        "content": {"language": "en", "max_post_length": 300},
        "entries": [
            {"entry_id": "e-0001", "character": "della", "publish_after": "0s", "text": "First."},
            {"entry_id": "e-0002", "character": "della", "publish_after": "12h",
             "text": "Second."},
        ],
    }
    data.update(overrides)
    return data


def valid_project(**overrides) -> dict:
    return project_data("SS", **overrides)


# --- sample project -------------------------------------------------------------------


def test_sample_project_files_validate():
    """Checks that the sample project files in tests/fixtures all match their models.

    Expected: no error when each file is loaded.
    If it fails: a model was changed in a way that breaks the sample files. Either update the
    model (if the change is intended) or the fixture. The error names the file and field.
    """
    from microblogger.common.files import load_yaml

    load_yaml(SAMPLE_FILES / "chronicle.yaml", Chronicle)
    load_yaml(SAMPLE_FILES / "project.yaml", ProjectConfig)
    load_yaml(SAMPLE_FILES / "publication-ledger.yaml", Ledger)


# --- generation request ---------------------------------------------------------------


def test_request_accepts_a_complete_request():
    """Checks that a complete generation request is accepted and its defaults are applied.

    Expected: the 12h frequency is read as a timedelta, and the stage model defaults to gpt-4o.
    If it fails: ProjectConfig rejects a valid request, or duration parsing changed.
    """
    request = ProjectConfig.model_validate(valid_request())
    assert request.schedule.frequency == timedelta(hours=12)
    assert request.generation.models.chapter_analysis == "gpt-4o"


@pytest.mark.parametrize("path", ["./book.pdf", "./book", "./book.TXT.bak"])
def test_request_rejects_unsupported_source_formats(path):
    """Checks that only .txt and .epub source files are accepted (SG-2).

    Expected: a ValidationError for .pdf, a file with no extension, and a double extension
    where the final part is not supported.
    If it fails: SourceInfo._supported_extension() accepts a format it should not.
    """
    data = valid_request()
    data["source"]["document_path"] = path
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)


def test_request_accepts_epub_and_upper_case_extension():
    """Checks that .epub is accepted and the extension check ignores case (BOOK.EPUB is fine).

    Expected: no error.
    If it fails: the extension check is case-sensitive, or .epub is no longer supported.
    """
    data = valid_request()
    data["source"]["document_path"] = "./book.EPUB"
    ProjectConfig.model_validate(data)


def test_request_needs_a_frequency_or_a_daily_cap():
    """Checks that the schedule states at least one limit: a frequency or a daily post cap.

    Expected: a ValidationError naming "frequency or max_posts_per_calendar_day".
    If it fails: ScheduleInfo._has_a_constraint() was removed, so the generator would have no
    spacing rule to follow.
    """
    data = valid_request()
    data["schedule"] = {"timezone": "UTC"}
    with pytest.raises(ValidationError, match="frequency or max_posts_per_calendar_day"):
        ProjectConfig.model_validate(data)


def test_request_story_id_must_be_url_safe():
    """Checks that the story id can be used in a URL (letters, digits, - and _ only).

    Expected: a ValidationError containing "URL-safe" for an id with a space and "!".
    If it fails: StoryInfo._id_is_url_safe() or URL_SAFE_ID changed.
    """
    data = valid_request()
    data["story"]["id"] = "my story!"
    with pytest.raises(ValidationError, match="URL-safe"):
        ProjectConfig.model_validate(data)


def test_request_rejects_empty_stage_model():
    """Checks that a stage's model name cannot be an empty string.

    Expected: a ValidationError.
    If it fails: StageModels lost its min_length=1 rule, so the AI call would get no model.
    """
    data = valid_request()
    data["generation"]["models"] = {"story_planning": ""}
    with pytest.raises(ValidationError):
        ProjectConfig.model_validate(data)


def test_request_rejects_hours_outside_a_day():
    """Checks that allowed_hours only holds hours 0 to 23.

    Expected: a ValidationError containing "between 0 and 23" for the hour 25.
    If it fails: ScheduleInfo._hours_in_range() was changed.
    """
    data = valid_request()
    data["schedule"]["allowed_hours"] = [25]
    with pytest.raises(ValidationError, match="between 0 and 23"):
        ProjectConfig.model_validate(data)


def test_request_defaults_to_three_stages_on_gpt_4o_and_no_research():
    """Checks the defaults when the generation section is missing: gpt-4o for every stage and
    research switched off.

    Expected: blog_generation is gpt-4o and allow_research is False.
    If it fails: a default in GenerationInfo or StageModels changed. This affects cost and the
    no-internet rule.
    """
    data = valid_request()
    del data["generation"]
    request = ProjectConfig.model_validate(data)
    assert request.generation.models.blog_generation == "gpt-4o"
    assert request.generation.allow_research is False


# --- chronicle ------------------------------------------------------------------------


def test_chronicle_accepts_valid_entries():
    """Checks that a well-formed chronicle with two entries is accepted.

    Expected: no error. This is the baseline for the rule tests below.
    If it fails: a required field or the entry format changed.
    """
    Chronicle.model_validate(valid_chronicle())


def test_chronicle_rejects_no_entries():
    """Checks that a chronicle with no entries is refused, so an empty story is never written.

    Expected: a ValidationError containing "needs at least one".
    If it fails: Chronicle._check_entries() no longer checks for an empty list.
    """
    with pytest.raises(ValidationError, match="needs at least one"):
        Chronicle.model_validate(valid_chronicle(entries=[]))


def test_chronicle_rejects_duplicate_entry_ids():
    """Checks that two entries cannot share an entry_id (the ledger is keyed by it).

    Expected: a ValidationError naming the duplicate id 'e-1'.
    If it fails: Chronicle._check_unique_ids() is missing or broken.
    """
    entries = [
        {"entry_id": "e-1", "character": "della", "publish_after": "0s", "text": "a"},
        {"entry_id": "e-1", "character": "della", "publish_after": "1h", "text": "b"},
    ]
    with pytest.raises(ValidationError, match="duplicate entry_id 'e-1'"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_first_offset_must_be_zero():
    """Checks that the first entry is at offset 0s (time zero is the first post, SG-7).

    Expected: a ValidationError saying the first entry must have publish_after 0s.
    If it fails: Chronicle._check_offsets() no longer checks the first entry.
    """
    entries = [{"entry_id": "e-1", "character": "della", "publish_after": "1h", "text": "a"}]
    with pytest.raises(ValidationError, match="must have publish_after 0s"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_offsets_must_not_decrease():
    """Checks that offsets never go backwards in file order (12h, then 6h is refused).

    Expected: a ValidationError naming the entry 'e-3' that goes back in time.
    If it fails: Chronicle._check_offsets() does not compare neighbouring entries.
    """
    entries = [
        {"entry_id": "e-1", "character": "della", "publish_after": "0s", "text": "a"},
        {"entry_id": "e-2", "character": "della", "publish_after": "12h", "text": "b"},
        {"entry_id": "e-3", "character": "della", "publish_after": "6h", "text": "c"},
    ]
    with pytest.raises(ValidationError, match="'e-3'"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_text_over_the_limit_names_the_entry():
    """Checks that a post longer than max_post_length (300) is refused, and the message
    names the entry and the limit.

    Expected: a ValidationError mentioning 'e-9' and "limit is 300".
    If it fails: Chronicle._check_lengths() is not applied, or the limit is read from the wrong place.
    """
    entries = [{"entry_id": "e-9", "character": "della", "publish_after": "0s", "text": "x" * 301}]
    with pytest.raises(ValidationError, match="'e-9'.*limit is 300"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_without_a_limit_skips_the_length_check():
    """Checks that without max_post_length in the chronicle, long posts are not checked.

    Expected: a 500-character post is accepted.
    If it fails: the length check runs on a missing limit, or treats None as zero.
    """
    entries = [{"entry_id": "e-1", "character": "della", "publish_after": "0s", "text": "x" * 500}]
    Chronicle.model_validate(valid_chronicle(content={"language": "en"}, entries=entries))


def test_chronicle_rejects_empty_text():
    """Checks that an entry with empty text is refused (there is nothing to post).

    Expected: a ValidationError.
    If it fails: ChronicleEntry._fields_match_kind() no longer requires a text for a post.
    """
    entries = [{"entry_id": "e-1", "character": "della", "publish_after": "0s", "text": ""}]
    with pytest.raises(ValidationError):
        Chronicle.model_validate(valid_chronicle(entries=entries))


# --- project configuration ------------------------------------------------------------


def test_project_accepts_bluesky():
    """Checks that a project.yaml for Bluesky is accepted, with the default service URL and
    dry_run off.

    Expected: service_url is https://bsky.social and dry_run is False.
    If it fails: a default in CharacterConfig or PublishingConfig changed.
    """
    config = ProjectConfig.model_validate(valid_project())
    assert config.characters[0].service_url == "https://bsky.social"
    assert config.publishing.dry_run is False


def test_project_rejects_other_platforms_clearly():
    """Checks that a platform other than bluesky is refused with a clear reason.

    Expected: a ValidationError saying "unsupported platform 'threads'".
    If it fails: ProjectConfig._supported_platform() was changed or removed.
    """
    with pytest.raises(ValidationError, match="unsupported platform 'threads'"):
        ProjectConfig.model_validate(valid_project(platform="threads"))


def test_project_empty_origin_counts_as_missing():
    """Checks that a blank origin (spaces only) is read as no origin, not as an error.

    Expected: publishing.origin is None, so the publish run reports it as missing.
    If it fails: PublishingConfig._empty_origin_is_missing() is not applied before parsing.
    """
    config = ProjectConfig.model_validate(valid_project(publishing={"origin": "  "}))
    assert config.publishing.origin is None


def test_project_origin_without_timezone_is_rejected():
    """Checks that the origin must include a timezone (an ambiguous time is refused).

    Expected: a ValidationError about the origin, for "2026-12-10T08:00:00" with no Z or offset.
    If it fails: the origin field accepts naive datetimes, so it would be read in local time.
    """
    with pytest.raises(ValidationError, match="publishing.origin|origin"):
        ProjectConfig.model_validate(valid_project(publishing={"origin": "2026-12-10T08:00:00"}))


def test_project_ignores_unknown_fields_such_as_the_old_max_lateness():
    """Checks that unknown fields in project.yaml are ignored, so old files still load.

    Setup: a removed field (max_lateness) is still present. Expected: the file loads.
    If it fails: the models were made strict (extra="forbid"), which would break older files.
    """
    config = ProjectConfig.model_validate(valid_project(max_lateness="48h"))
    assert config.platform == "bluesky"


# --- ledger and cache ------------------------------------------------------------------


def test_ledger_time_adjustment_defaults_to_zero_and_round_trips():
    """Checks that time_adjustment defaults to 0s, parses "12s", and is written back as "12s".

    Expected: timedelta(0) by default, timedelta(12 s) from "12s", and "12s" on output.
    If it fails: the Duration type's parse or format rules changed (the ledger file depends on them).
    """
    ledger = Ledger.model_validate({"schema_version": 1, "story_id": "s"})
    assert ledger.time_adjustment == timedelta(0)
    ledger = Ledger.model_validate(
        {"schema_version": 1, "story_id": "s", "time_adjustment": "12s"}
    )
    assert ledger.time_adjustment == timedelta(seconds=12)
    assert ledger.model_dump(mode="json")["time_adjustment"] == "12s"


def test_ledger_status_must_be_known():
    """Checks that a ledger entry status must be unpublished, published or failed.

    Expected: a ValidationError for the status "skipped".
    If it fails: LedgerStatus was widened, so an unknown state would pass silently.
    """
    data = {"schema_version": 1, "story_id": "s", "entries": {"e-1": {"status": "skipped"}}}
    with pytest.raises(ValidationError):
        Ledger.model_validate(data)


def test_cache_stage_must_be_known():
    """Checks that a cache file's stage must be one of the three known stage names.

    Expected: a ValidationError for the misspelt stage "chapter_summary".
    If it fails: the Literal list of stages in CacheFile is out of step with stages.py.
    """
    data = {
        "schema_version": 1,
        "stage": "chapter_summary",
        "model": "gpt-4o",
        "generated_at": "2026-12-02T21:00:00Z",
    }
    with pytest.raises(ValidationError):
        CacheFile.model_validate(data)


def test_cache_records_parameters():
    """Checks that the settings used for an AI call (for example temperature) are kept in the
    cache file, so a later run can see how a result was made (SG-12).

    Expected: parameters == {"temperature": 0.7}.
    If it fails: CacheFile drops the parameters field.
    """
    cache = CacheFile.model_validate(
        {
            "schema_version": 1,
            "stage": "blog_generation",
            "model": "gpt-4o",
            "parameters": {"temperature": 0.7},
            "generated_at": "2026-12-02T21:00:00Z",
        }
    )
    assert cache.parameters == {"temperature": 0.7}


# --- chronicle entries of revision 4 (MC-20) ---------------------------------------------


def _entry(entry_id, character, offset, kind="post", **fields):
    data = {"entry_id": entry_id, "character": character, "publish_after": offset, "kind": kind}
    data.update(fields)
    return data


def test_chronicle_accepts_every_reaction_kind():
    """Checks MC-20: a reply, quote, like and repost name an earlier entry of another character;
    a follow and an unfollow name a character.

    Expected: no error.
    If it fails: a kind rule in ChronicleEntry or _check_targets() is too strict.
    """
    entries = [
        _entry("e-1", "della", "0s", text="Hello"),
        _entry("e-2", "jim", "1h", "follow", target_character="della"),
        _entry("e-3", "jim", "2h", "like", target="e-1"),
        _entry("e-4", "jim", "2h", "reply", target="e-1", text="Hi"),
        _entry("e-5", "della", "3h", "reply", target="e-4", text="Hi again"),
        _entry("e-6", "jim", "4h", "repost", target="e-1"),
        _entry("e-7", "jim", "5h", "quote", target="e-5", text="Look"),
        _entry("e-8", "jim", "6h", "unfollow", target_character="della"),
    ]
    Chronicle.model_validate(valid_chronicle(entries=entries))


@pytest.mark.parametrize(
    "bad, message",
    [
        (_entry("e-2", "jim", "1h", "like", target="e-9"), "not an earlier entry"),
        (_entry("e-2", "della", "1h", "like", target="e-1"), "same character"),
        (_entry("e-2", "jim", "1h", "like"), "needs a target"),
        (_entry("e-2", "jim", "1h", "like", target="e-1", text="x"), "has no text"),
        (_entry("e-2", "jim", "1h", "reply", target="e-1"), "needs a text"),
        (_entry("e-2", "jim", "1h", "follow"), "needs a target_character"),
        (_entry("e-2", "jim", "1h", "follow", target_character="jim"), "its own character"),
        (_entry("e-2", "joe", "1h", text="x"), "not in the chronicle's characters"),
    ],
)
def test_chronicle_refuses_reactions_that_break_the_rules(bad, message):
    """Checks the rules of MC-20 on reactions: the target is earlier, by another character; a
    kind has the fields it needs and no others; the character is listed.

    Expected: a ValidationError with the given message.
    If it fails: the matching check in ChronicleEntry, _check_targets() or _check_characters()
    (common/models.py) was loosened, and the Blogger could meet an entry it cannot publish.
    """
    entries = [_entry("e-1", "della", "0s", text="Hello"), bad]
    with pytest.raises(ValidationError, match=message):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_a_like_cannot_be_the_target_of_a_reply():
    """Checks that only posts, replies and quotes can be targets (a like has no post to answer).

    Expected: a ValidationError saying only posts, replies and quotes can be targets.
    If it fails: _check_targets() no longer checks the kind of the target.
    """
    entries = [
        _entry("e-1", "della", "0s", text="Hello"),
        _entry("e-2", "jim", "1h", "like", target="e-1"),
        _entry("e-3", "della", "2h", "reply", target="e-2", text="?"),
    ]
    with pytest.raises(ValidationError, match="only posts, replies and quotes"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_link_buffer_must_leave_room():
    """Checks that content.link_buffer is smaller than max_post_length (MC-11).

    Expected: a ValidationError for a buffer of 300 with a limit of 300.
    If it fails: ContentInfo._buffer_leaves_room() was removed; the generator would be asked
    for posts of 0 characters.
    """
    with pytest.raises(ValidationError, match="link_buffer"):
        ProjectConfig.model_validate(project_data(content={"max_post_length": 300,
                                                           "link_buffer": 300}))
