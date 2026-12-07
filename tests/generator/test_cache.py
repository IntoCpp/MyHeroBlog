from datetime import datetime, timezone

import pytest

from microblogger.common.errors import GenerationError
from microblogger.generator.cache import load_cache, write_cache
from microblogger.generator.stages import STAGES

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("spec", STAGES, ids=lambda s: s.name)
def test_round_trip_returns_the_same_payload(tmp_path, spec, canned_payloads):
    """Checks that each of the three stage payloads survives a write and a read unchanged.

    Expected: the payload read back equals the payload written.
    If it fails: the payload model and the cache file's format no longer agree for this stage.
    """
    path = tmp_path / f"cache-{spec.name}.yaml"
    payload = canned_payloads[spec.name]

    write_cache(path, spec, payload, "gpt-4o", {"temperature": 0.2}, NOW)
    loaded = load_cache(path, spec)

    assert loaded == payload


def test_missing_file_returns_none(tmp_path):
    """Checks that a stage with no cache file returns None, which means "run the AI call".

    Expected: None.
    If it fails: the pipeline would think a cache exists, or the missing file raises an error.
    """
    spec = STAGES[0]
    assert load_cache(tmp_path / "cache-chapter-analysis.yaml", spec) is None


def test_write_records_model_parameters_and_stage(tmp_path, canned_payloads):
    """Checks that the cache file's text names the stage, the model and the settings.

    Expected: "stage: story_planning", "model: gpt-4o" and "temperature: 0.2" appear in the file.
    If it fails: write_cache() dropped a field, so the file cannot show how it was made.
    """
    spec = STAGES[1]
    path = tmp_path / "cache-story-planning.yaml"

    write_cache(path, spec, canned_payloads[spec.name], "gpt-4o", {"temperature": 0.2}, NOW)

    text = path.read_text(encoding="utf-8")
    assert "stage: story_planning" in text
    assert "model: gpt-4o" in text
    assert "temperature: 0.2" in text


def test_wrong_stage_is_refused(tmp_path, canned_payloads):
    """Checks that a cache file for one stage cannot be used for another.

    Setup: a chapter_analysis cache is loaded as story_planning. Expected: GenerationError
    naming the stage the file holds, and the message says to delete the file.
    If it fails: stale or copied cache files would be used silently for the wrong stage.
    """
    chapter_spec, planning_spec = STAGES[0], STAGES[1]
    path = tmp_path / "cache.yaml"
    write_cache(path, chapter_spec, canned_payloads["chapter_analysis"], "gpt-4o", {}, NOW)

    with pytest.raises(GenerationError, match="holds stage 'chapter_analysis'"):
        load_cache(path, planning_spec)


def test_unparseable_file_says_how_to_recover(tmp_path):
    """Checks that a damaged cache file (not valid YAML) stops the run with a recovery step
    (SG-26).

    Expected: GenerationError with "This is a blocker: delete cache-chapter-analysis.yaml".
    If it fails: the message does not tell the operator how to recover.
    """
    path = tmp_path / "cache-chapter-analysis.yaml"
    path.write_text("schema_version: [unclosed", encoding="utf-8")

    with pytest.raises(GenerationError, match="This is a blocker: delete cache-chapter-analysis.yaml to run stage 'chapter_analysis' again"):
        load_cache(path, STAGES[0])


def test_invalid_payload_names_the_field(tmp_path):
    """Checks that a cache file with a well-formed header but a broken payload names the field
    that is wrong.

    Setup: chapters is a string instead of a list. Expected: GenerationError "invalid payload at
    'chapters'".
    If it fails: the operator cannot tell which part of the cache to fix or delete.
    """
    path = tmp_path / "cache-chapter-analysis.yaml"
    path.write_text(
        "schema_version: 1\n"
        "stage: chapter_analysis\n"
        "model: gpt-4o\n"
        "generated_at: '2026-12-04T09:00:00+00:00'\n"
        "payload:\n"
        "  chapters: not-a-list\n",
        encoding="utf-8",
    )

    with pytest.raises(GenerationError, match="invalid payload at 'chapters'"):
        load_cache(path, STAGES[0])


def test_invalid_payload_message_has_no_pydantic_prefix(tmp_path):
    """Checks that the message for a bad duration in a cache payload is readable: no "Value error,"
    prefix from Pydantic, and it says "invalid duration".

    Expected: GenerationError containing "invalid duration" and not "Value error".
    If it fails: the message cleaning in common/files.py (error_message) is not applied here.
    """
    path = tmp_path / "cache-blog-generation.yaml"
    path.write_text(
        "schema_version: 1\n"
        "stage: blog_generation\n"
        "model: gpt-4o\n"
        "generated_at: '2026-12-04T09:00:00+00:00'\n"
        "payload:\n"
        "  entries:\n"
        "    - entry_id: e-0001\n"
        "      publish_after: PT12H\n"
        "      text: Hello\n",
        encoding="utf-8",
    )

    with pytest.raises(GenerationError, match="invalid duration") as caught:
        load_cache(path, STAGES[2])
    assert "Value error" not in str(caught.value)
