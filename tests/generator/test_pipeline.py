from datetime import datetime, timezone

import pytest

from microblogger.common.errors import FileMissingError, GenerationError
from microblogger.common.files import load_yaml
from microblogger.common.models import Chronicle, ChronicleEntry
from microblogger.common.source import read_source
from microblogger.generator.pipeline import run_generator
from microblogger.generator.stages import BlogGeneration

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
STAGE_ORDER = ["chapter_analysis", "story_planning", "blog_generation"]


def _run(project_dir, runner):
    return run_generator(project_dir, runner, now=lambda: NOW)


def test_full_run_writes_chronicle_and_all_caches(project_dir, fake_runner):
    chronicle = _run(project_dir, fake_runner)

    assert fake_runner.stage_names == STAGE_ORDER
    assert [entry.entry_id for entry in chronicle.entries] == ["e-0001", "e-0002", "e-0003"]
    assert chronicle.story.id == "gift-of-the-magi-della"
    assert chronicle.generated_at == NOW
    assert (project_dir / "chronicle.yaml").is_file()
    assert (project_dir / "cache-chapter-analysis.yaml").is_file()
    assert (project_dir / "cache-story-planning.yaml").is_file()
    assert (project_dir / "cache-blog-generation.yaml").is_file()


def test_chronicle_on_disk_matches_the_returned_chronicle(project_dir, fake_runner):
    chronicle = _run(project_dir, fake_runner)

    assert load_yaml(project_dir / "chronicle.yaml", Chronicle) == chronicle


def test_second_run_uses_only_the_cache(project_dir, make_runner):
    _run(project_dir, make_runner())

    second = make_runner()
    chronicle = _run(project_dir, second)

    assert second.calls == []
    assert len(chronicle.entries) == 3


def test_deleting_one_cache_reruns_only_that_stage(project_dir, make_runner):
    _run(project_dir, make_runner())
    (project_dir / "cache-blog-generation.yaml").unlink()

    rerun = make_runner()
    _run(project_dir, rerun)

    assert rerun.stage_names == ["blog_generation"]


def test_later_stages_receive_earlier_outputs_and_stage_one_gets_the_source(project_dir, fake_runner):
    _run(project_dir, fake_runner)
    inputs = {name: text for name, _, text in fake_runner.calls}

    source = read_source(project_dir / "TheGiftOfTheMagi.txt")
    a_long_line = next(line for line in source.splitlines() if len(line) > 40)
    assert "Source text:" in inputs["chapter_analysis"]
    assert a_long_line in inputs["chapter_analysis"]

    assert "Source text:" not in inputs["story_planning"]
    assert "Output of stage chapter_analysis:" in inputs["story_planning"]

    assert "Output of stage story_planning:" in inputs["blog_generation"]
    assert "Output of stage chapter_analysis:" in inputs["blog_generation"]


def test_each_stage_uses_the_model_named_in_the_request(project_dir, fake_runner):
    request_path = project_dir / "generation-request.yaml"
    text = request_path.read_text(encoding="utf-8")
    text = text.replace('chapter_analysis: "gpt-4o"', 'chapter_analysis: "model-a"')
    text = text.replace('blog_generation: "gpt-4o"', 'blog_generation: "model-c"')
    request_path.write_text(text, encoding="utf-8")

    _run(project_dir, fake_runner)

    models = {name: model for name, model, _ in fake_runner.calls}
    assert models == {
        "chapter_analysis": "model-a",
        "story_planning": "gpt-4o",
        "blog_generation": "model-c",
    }


def test_cache_file_records_model_and_parameters(project_dir, fake_runner):
    _run(project_dir, fake_runner)

    text = (project_dir / "cache-story-planning.yaml").read_text(encoding="utf-8")
    assert "model: gpt-4o" in text
    assert "fake: true" in text


def test_stage_failure_keeps_the_old_chronicle_and_the_earlier_cache(project_dir, make_runner):
    chronicle_path = project_dir / "chronicle.yaml"
    before = chronicle_path.read_text(encoding="utf-8")

    with pytest.raises(GenerationError, match="fake failure in stage story_planning"):
        _run(project_dir, make_runner(fail_on="story_planning"))

    assert chronicle_path.read_text(encoding="utf-8") == before
    assert (project_dir / "cache-chapter-analysis.yaml").is_file()
    assert not (project_dir / "cache-story-planning.yaml").exists()


def test_run_after_a_failure_resumes_at_the_failed_stage(project_dir, make_runner):
    with pytest.raises(GenerationError):
        _run(project_dir, make_runner(fail_on="story_planning"))

    resumed = make_runner()
    _run(project_dir, resumed)

    assert resumed.stage_names == ["story_planning", "blog_generation"]


def test_invalid_generated_chronicle_is_not_written(project_dir, make_runner, canned_payloads):
    canned_payloads["blog_generation"] = BlogGeneration(
        entries=[ChronicleEntry(entry_id="e-0001", publish_after="1h", text="Too late to start.")]
    )
    chronicle_path = project_dir / "chronicle.yaml"
    before = chronicle_path.read_text(encoding="utf-8")

    with pytest.raises(GenerationError, match="must have publish_after 0s"):
        _run(project_dir, make_runner(payloads=canned_payloads))

    assert chronicle_path.read_text(encoding="utf-8") == before


def test_empty_generation_is_refused_and_keeps_the_old_chronicle(project_dir, make_runner, canned_payloads):
    canned_payloads["blog_generation"] = BlogGeneration(entries=[])
    chronicle_path = project_dir / "chronicle.yaml"
    before = chronicle_path.read_text(encoding="utf-8")

    with pytest.raises(GenerationError, match="has no entries"):
        _run(project_dir, make_runner(payloads=canned_payloads))

    assert chronicle_path.read_text(encoding="utf-8") == before


def test_research_flag_is_refused_until_it_exists(project_dir, fake_runner):
    request_path = project_dir / "generation-request.yaml"
    request_path.write_text(
        request_path.read_text(encoding="utf-8").replace("allow_research: false", "allow_research: true"),
        encoding="utf-8",
    )

    with pytest.raises(GenerationError, match="web research is not available yet"):
        _run(project_dir, fake_runner)
    assert fake_runner.calls == []


def test_missing_source_document_is_reported(project_dir, fake_runner):
    (project_dir / "TheGiftOfTheMagi.txt").unlink()

    with pytest.raises(FileMissingError, match="source document not found"):
        _run(project_dir, fake_runner)
    assert fake_runner.calls == []
