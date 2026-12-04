from datetime import datetime, timezone

import pytest

from microblogger.common.errors import GenerationError
from microblogger.generator.cache import load_cache, write_cache
from microblogger.generator.stages import STAGES

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("spec", STAGES, ids=lambda s: s.name)
def test_round_trip_returns_the_same_payload(tmp_path, spec, canned_payloads):
    path = tmp_path / f"cache-{spec.name}.yaml"
    payload = canned_payloads[spec.name]

    write_cache(path, spec, payload, "gpt-4o", {"temperature": 0.2}, NOW)
    loaded = load_cache(path, spec)

    assert loaded == payload


def test_missing_file_returns_none(tmp_path):
    spec = STAGES[0]
    assert load_cache(tmp_path / "cache-chapter-analysis.yaml", spec) is None


def test_write_records_model_parameters_and_stage(tmp_path, canned_payloads):
    spec = STAGES[1]
    path = tmp_path / "cache-story-planning.yaml"

    write_cache(path, spec, canned_payloads[spec.name], "gpt-4o", {"temperature": 0.2}, NOW)

    text = path.read_text(encoding="utf-8")
    assert "stage: story_planning" in text
    assert "model: gpt-4o" in text
    assert "temperature: 0.2" in text


def test_wrong_stage_is_refused(tmp_path, canned_payloads):
    chapter_spec, planning_spec = STAGES[0], STAGES[1]
    path = tmp_path / "cache.yaml"
    write_cache(path, chapter_spec, canned_payloads["chapter_analysis"], "gpt-4o", {}, NOW)

    with pytest.raises(GenerationError, match="holds stage 'chapter_analysis'"):
        load_cache(path, planning_spec)


def test_unparseable_file_says_how_to_recover(tmp_path):
    path = tmp_path / "cache-chapter-analysis.yaml"
    path.write_text("schema_version: [unclosed", encoding="utf-8")

    with pytest.raises(GenerationError, match="This is a blocker: delete cache-chapter-analysis.yaml to run stage 'chapter_analysis' again"):
        load_cache(path, STAGES[0])


def test_invalid_payload_names_the_field(tmp_path):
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
