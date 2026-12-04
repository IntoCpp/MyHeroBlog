from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from microblogger.common.models import (
    CacheFile,
    Chronicle,
    GenerationRequest,
    Ledger,
    ProjectConfig,
)

SAMPLE_FILES = Path(__file__).resolve().parents[2] / "test_data" / "the_gift_of_the_magi"


def valid_request() -> dict:
    return {
        "schema_version": 1,
        "story": {"id": "gift-of-the-magi-della", "title": "The Gift of the Magi"},
        "source": {"document_path": "./TheGiftOfTheMagi.txt"},
        "character": {"name": "Della", "identity": "Young wife", "perspective": "first_person"},
        "schedule": {"timezone": "UTC", "frequency": "12h", "allowed_hours": [8, 12, 18]},
        "content": {"language": "en", "max_post_length": 300},
        "generation": {"allow_research": False},
    }


def valid_chronicle(**overrides) -> dict:
    data = {
        "schema_version": 1,
        "story": {"id": "s", "title": "T", "character_name": "Della"},
        "generated_at": "2026-12-02T18:00:00Z",
        "content": {"language": "en", "max_post_length": 300},
        "entries": [
            {"entry_id": "e-0001", "publish_after": "0s", "text": "First."},
            {"entry_id": "e-0002", "publish_after": "12h", "text": "Second."},
        ],
    }
    data.update(overrides)
    return data


def valid_project(**overrides) -> dict:
    data = {
        "schema_version": 1,
        "platform": "bluesky",
        "account": {"handle_env": "BLUESKY_HANDLE", "app_password_env": "BLUESKY_APP_PASSWORD"},
        "publishing": {"origin": "2026-12-10T08:00:00Z", "dry_run": False},
    }
    data.update(overrides)
    return data


# --- sample project -------------------------------------------------------------------


def test_sample_project_files_validate():
    from microblogger.common.files import load_yaml

    load_yaml(SAMPLE_FILES / "generation-request.yaml", GenerationRequest)
    load_yaml(SAMPLE_FILES / "chronicle.yaml", Chronicle)
    load_yaml(SAMPLE_FILES / "project.yaml", ProjectConfig)
    load_yaml(SAMPLE_FILES / "publication-ledger.yaml", Ledger)


# --- generation request ---------------------------------------------------------------


def test_request_accepts_a_complete_request():
    request = GenerationRequest.model_validate(valid_request())
    assert request.schedule.frequency == timedelta(hours=12)
    assert request.generation.models.chapter_analysis == "gpt-4o"


@pytest.mark.parametrize("path", ["./book.pdf", "./book", "./book.TXT.bak"])
def test_request_rejects_unsupported_source_formats(path):
    data = valid_request()
    data["source"]["document_path"] = path
    with pytest.raises(ValidationError):
        GenerationRequest.model_validate(data)


def test_request_accepts_epub_and_upper_case_extension():
    data = valid_request()
    data["source"]["document_path"] = "./book.EPUB"
    GenerationRequest.model_validate(data)


def test_request_needs_a_frequency_or_a_daily_cap():
    data = valid_request()
    data["schedule"] = {"timezone": "UTC"}
    with pytest.raises(ValidationError, match="frequency or max_posts_per_calendar_day"):
        GenerationRequest.model_validate(data)


def test_request_story_id_must_be_url_safe():
    data = valid_request()
    data["story"]["id"] = "my story!"
    with pytest.raises(ValidationError, match="URL-safe"):
        GenerationRequest.model_validate(data)


def test_request_rejects_empty_stage_model():
    data = valid_request()
    data["generation"]["models"] = {"story_planning": ""}
    with pytest.raises(ValidationError):
        GenerationRequest.model_validate(data)


def test_request_rejects_hours_outside_a_day():
    data = valid_request()
    data["schedule"]["allowed_hours"] = [25]
    with pytest.raises(ValidationError, match="between 0 and 23"):
        GenerationRequest.model_validate(data)


def test_request_defaults_to_three_stages_on_gpt_4o_and_no_research():
    data = valid_request()
    del data["generation"]
    request = GenerationRequest.model_validate(data)
    assert request.generation.models.blog_generation == "gpt-4o"
    assert request.generation.allow_research is False


# --- chronicle ------------------------------------------------------------------------


def test_chronicle_accepts_valid_entries():
    Chronicle.model_validate(valid_chronicle())


def test_chronicle_rejects_no_entries():
    with pytest.raises(ValidationError, match="needs at least one"):
        Chronicle.model_validate(valid_chronicle(entries=[]))


def test_chronicle_rejects_duplicate_entry_ids():
    entries = [
        {"entry_id": "e-1", "publish_after": "0s", "text": "a"},
        {"entry_id": "e-1", "publish_after": "1h", "text": "b"},
    ]
    with pytest.raises(ValidationError, match="duplicate entry_id 'e-1'"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_first_offset_must_be_zero():
    entries = [{"entry_id": "e-1", "publish_after": "1h", "text": "a"}]
    with pytest.raises(ValidationError, match="must have publish_after 0s"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_offsets_must_not_decrease():
    entries = [
        {"entry_id": "e-1", "publish_after": "0s", "text": "a"},
        {"entry_id": "e-2", "publish_after": "12h", "text": "b"},
        {"entry_id": "e-3", "publish_after": "6h", "text": "c"},
    ]
    with pytest.raises(ValidationError, match="'e-3'"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_text_over_the_limit_names_the_entry():
    entries = [{"entry_id": "e-9", "publish_after": "0s", "text": "x" * 301}]
    with pytest.raises(ValidationError, match="'e-9'.*limit is 300"):
        Chronicle.model_validate(valid_chronicle(entries=entries))


def test_chronicle_without_a_limit_skips_the_length_check():
    entries = [{"entry_id": "e-1", "publish_after": "0s", "text": "x" * 500}]
    Chronicle.model_validate(valid_chronicle(content={"language": "en"}, entries=entries))


def test_chronicle_rejects_empty_text():
    entries = [{"entry_id": "e-1", "publish_after": "0s", "text": ""}]
    with pytest.raises(ValidationError):
        Chronicle.model_validate(valid_chronicle(entries=entries))


# --- project configuration ------------------------------------------------------------


def test_project_accepts_bluesky():
    config = ProjectConfig.model_validate(valid_project())
    assert config.account.service_url == "https://bsky.social"
    assert config.publishing.dry_run is False


def test_project_rejects_other_platforms_clearly():
    with pytest.raises(ValidationError, match="unsupported platform 'threads'"):
        ProjectConfig.model_validate(valid_project(platform="threads"))


def test_project_empty_origin_counts_as_missing():
    config = ProjectConfig.model_validate(valid_project(publishing={"origin": "  "}))
    assert config.publishing.origin is None


def test_project_origin_without_timezone_is_rejected():
    with pytest.raises(ValidationError, match="publishing.origin|origin"):
        ProjectConfig.model_validate(valid_project(publishing={"origin": "2026-12-10T08:00:00"}))


def test_project_ignores_unknown_fields_such_as_the_old_max_lateness():
    config = ProjectConfig.model_validate(valid_project(max_lateness="48h"))
    assert config.platform == "bluesky"


# --- ledger and cache ------------------------------------------------------------------


def test_ledger_time_adjustment_defaults_to_zero_and_round_trips():
    ledger = Ledger.model_validate({"schema_version": 1, "story_id": "s"})
    assert ledger.time_adjustment == timedelta(0)
    ledger = Ledger.model_validate(
        {"schema_version": 1, "story_id": "s", "time_adjustment": "12s"}
    )
    assert ledger.time_adjustment == timedelta(seconds=12)
    assert ledger.model_dump(mode="json")["time_adjustment"] == "12s"


def test_ledger_status_must_be_known():
    data = {"schema_version": 1, "story_id": "s", "entries": {"e-1": {"status": "skipped"}}}
    with pytest.raises(ValidationError):
        Ledger.model_validate(data)


def test_cache_stage_must_be_known():
    data = {
        "schema_version": 1,
        "stage": "chapter_summary",
        "model": "gpt-4o",
        "generated_at": "2026-12-02T21:00:00Z",
    }
    with pytest.raises(ValidationError):
        CacheFile.model_validate(data)


def test_cache_records_parameters():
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
