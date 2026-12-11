from datetime import datetime, timezone

import pytest

from microblogger.common.errors import FileMissingError, GenerationError
from microblogger.common.files import load_yaml
from microblogger.common.models import Chronicle, ChronicleEntry, GenerationProgress
from microblogger.common.source import read_source
from microblogger.generator.pipeline import run_generator
from microblogger.generator.stages import BlogGeneration

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
STAGE_ORDER = ["chapter_analysis", "story_planning", "blog_generation"]


def _run(project_dir, runner, **kwargs):
    return run_generator(project_dir, runner, now=lambda: NOW, **kwargs)


def test_full_run_writes_chronicle_progress_and_part_caches(story_dir, fake_runner):
    """Checks a complete single-part run on the sample project with a fake AI.

    Expected: the three stages run in order, the chronicle has entries e-0001 to e-0003, the story
    id and time come from the request and the clock, the part's three cache files are written, and
    the progress file marks the story complete after one part.
    If it fails: the pipeline stops early, skips a stage, or a file is written under another name.
    """
    result = _run(story_dir, fake_runner)

    assert fake_runner.stage_names == STAGE_ORDER
    assert [entry.entry_id for entry in result.chronicle.entries] == [
        "e-0001",
        "e-0002",
        "e-0003",
    ]
    assert result.chronicle.story.id == "gift-of-the-magi-della"
    assert result.chronicle.generated_at == NOW
    assert (story_dir / "chronicle.yaml").is_file()
    assert (story_dir / "cache-part-001-chapter-analysis.yaml").is_file()
    assert (story_dir / "cache-part-001-story-planning.yaml").is_file()
    assert (story_dir / "cache-part-001-blog-generation.yaml").is_file()
    progress = load_yaml(story_dir / "generation-progress.yaml", GenerationProgress)
    assert progress.complete is True
    assert len(progress.parts) == 1


def test_chronicle_on_disk_matches_the_returned_chronicle(story_dir, fake_runner):
    """Checks that chronicle.yaml on disk is exactly the chronicle the run returns.

    Expected: loading the file gives an equal Chronicle.
    If it fails: the file is written from different data than the one validated, or the
    save or load round trip loses a field.
    """
    result = _run(story_dir, fake_runner)

    assert load_yaml(story_dir / "chronicle.yaml", Chronicle) == result.chronicle


def test_finished_story_makes_no_ai_call(story_dir, make_runner):
    """Checks that a second run on a complete story makes no AI call and writes nothing new.

    Expected: the fake runner is never called, the run reports complete, and the chronicle still
    has three entries.
    If it fails: every run on a finished story would spend money on the AI again.
    """
    _run(story_dir, make_runner())

    second = make_runner()
    result = _run(story_dir, second)

    assert second.calls == []
    assert result.complete is True
    assert result.parts_run == 0
    assert len(load_yaml(story_dir / "chronicle.yaml", Chronicle).entries) == 3


def test_later_stages_receive_earlier_outputs_and_stage_one_gets_the_source(story_dir, fake_runner):
    """Checks what text each stage gets. Only stage 1 receives the part's source text; each later
    stage receives the outputs of the earlier stages.

    Expected: "Source text of this part:" and a long line from the source appear in stage 1 only;
    stages 2 and 3 include the earlier stage outputs.
    If it fails: build_stage_input() sends the wrong material, which would make the AI write
    from the wrong context or repeat the whole source at every stage.
    """
    _run(story_dir, fake_runner)
    inputs = {name: text for name, _, text in fake_runner.calls}

    source = read_source(story_dir / "TheGiftOfTheMagi.txt")
    a_long_line = next(line for line in source.splitlines() if len(line) > 40)
    assert "Source text of this part:" in inputs["chapter_analysis"]
    assert a_long_line in inputs["chapter_analysis"]

    assert "Source text of this part:" not in inputs["story_planning"]
    assert "Output of stage chapter_analysis:" in inputs["story_planning"]

    assert "Output of stage story_planning:" in inputs["blog_generation"]
    assert "Output of stage chapter_analysis:" in inputs["blog_generation"]


def test_each_stage_uses_the_model_named_in_the_request(story_dir, fake_runner):
    """Checks that each stage uses the model set for it in generation-request.yaml.

    Setup: stage 1 and stage 3 get different models in the request. Expected: each stage
    passes its own model; stage 2 keeps the default gpt-4o.
    If it fails: the model is read from the wrong key, or the defaults are not applied.
    """
    request_path = story_dir / "generation-request.yaml"
    text = request_path.read_text(encoding="utf-8")
    text = text.replace('chapter_analysis: "gpt-4o"', 'chapter_analysis: "model-a"')
    text = text.replace('blog_generation: "gpt-4o"', 'blog_generation: "model-c"')
    request_path.write_text(text, encoding="utf-8")

    _run(story_dir, fake_runner)

    models = {name: model for name, model, _ in fake_runner.calls}
    assert models == {
        "chapter_analysis": "model-a",
        "story_planning": "gpt-4o",
        "blog_generation": "model-c",
    }


def test_cache_file_records_model_and_parameters(story_dir, fake_runner):
    """Checks that the story-planning cache file of part 1 records the model and the settings used,
    so a result can be traced later (SG-12).

    Expected: the file contains "model: gpt-4o" and the fake settings.
    If it fails: write_cache() is not given the model or parameters from the stage result.
    """
    _run(story_dir, fake_runner)

    text = (story_dir / "cache-part-001-story-planning.yaml").read_text(encoding="utf-8")
    assert "model: gpt-4o" in text
    assert "fake: true" in text


def test_stage_failure_writes_no_chronicle_and_keeps_the_earlier_cache(story_dir, make_runner):
    """Checks that a failing stage stops the run without writing chronicle.yaml, and keeps the
    cache of the stages that succeeded (ERR-3).

    Setup: story_planning fails. Expected: GenerationError, no chronicle, the chapter-analysis cache
    of part 1 exists and the story-planning cache does not.
    If it fails: a partial run writes a chronicle, or a failed stage leaves a cache file that would
    be reused as if it were good.
    """
    with pytest.raises(GenerationError, match="fake failure in stage story_planning"):
        _run(story_dir, make_runner(fail_on="story_planning"))

    assert not (story_dir / "chronicle.yaml").exists()
    assert (story_dir / "cache-part-001-chapter-analysis.yaml").is_file()
    assert not (story_dir / "cache-part-001-story-planning.yaml").exists()


def test_run_after_a_failure_resumes_at_the_failed_stage(story_dir, make_runner):
    """Checks that after a failure, the next run starts at the failed stage and does not
    repeat the stages that already succeeded.

    Expected: the second run calls story_planning and blog_generation only.
    If it fails: the caches are not used on the next run, so finished stages cost AI calls again.
    """
    with pytest.raises(GenerationError):
        _run(story_dir, make_runner(fail_on="story_planning"))

    resumed = make_runner()
    _run(story_dir, resumed)

    assert resumed.stage_names == ["story_planning", "blog_generation"]


def test_invalid_generated_chronicle_is_not_written(story_dir, make_runner, canned_payloads):
    """Checks that the final validation blocks a chronicle that breaks a rule, and that nothing
    is written when it does (ERR-3).

    Setup: the AI's first post is at offset 1h, not 0s. Expected: GenerationError naming the
    rule, and no chronicle.yaml.
    If it fails: validate_chronicle() is skipped, or the chronicle is written before validation.
    """
    canned_payloads["blog_generation"] = BlogGeneration(
        entries=[ChronicleEntry(entry_id="e-0001", publish_after="1h", text="Too late to start.")]
    )

    with pytest.raises(GenerationError, match="must have publish_after 0s"):
        _run(story_dir, make_runner(payloads=canned_payloads))

    assert not (story_dir / "chronicle.yaml").exists()


def test_empty_generation_is_refused(story_dir, make_runner, canned_payloads):
    """Checks that an AI result with no posts is refused, and no chronicle is written.

    Expected: GenerationError "has no entries", and no chronicle.yaml.
    If it fails: an empty story would be written as the chronicle.
    """
    canned_payloads["blog_generation"] = BlogGeneration(entries=[])

    with pytest.raises(GenerationError, match="has no entries"):
        _run(story_dir, make_runner(payloads=canned_payloads))

    assert not (story_dir / "chronicle.yaml").exists()


def test_research_flag_is_refused_until_it_exists(story_dir, fake_runner):
    """Checks that allow_research: true is refused, not silently ignored, because web research
    is not built yet.

    Expected: GenerationError saying research is not available, and no AI call is made.
    If it fails: the run would go ahead as if research were off, or research may mix in facts
    that are not in the source.
    """
    request_path = story_dir / "generation-request.yaml"
    request_path.write_text(
        request_path.read_text(encoding="utf-8").replace("allow_research: false", "allow_research: true"),
        encoding="utf-8",
    )

    with pytest.raises(GenerationError, match="web research is not available yet"):
        _run(story_dir, fake_runner)
    assert fake_runner.calls == []


def test_missing_source_document_is_reported(story_dir, fake_runner):
    """Checks that a missing source document stops the run before any AI call (ERR-2).

    Expected: FileMissingError "source document not found", and no stage runs.
    If it fails: the source is read after the stages start, which wastes an AI call.
    """
    (story_dir / "TheGiftOfTheMagi.txt").unlink()

    with pytest.raises(FileMissingError, match="source document not found"):
        _run(story_dir, fake_runner)
    assert fake_runner.calls == []


def test_every_stage_receives_the_schedule_and_the_writing_style(story_dir, fake_runner):
    """Checks that every stage's input includes the schedule and the writing style from the
    request. The stage prompts depend on these (SG-7, SG-13).

    Expected: each stage's input contains the writing style, the frequency, the daily cap, the
    allowed hours and the timezone, as they appear in the sample request.
    If it fails: _request_lines() in pipeline.py dropped a field, or the format changed. The
    prompts would then plan the schedule without the operator's constraints.
    """
    _run(story_dir, fake_runner)

    for _, _, text in fake_runner.calls:
        assert "Writing style: Warm, impulsive, intimate" in text
        assert "- Frequency (time between posts): 12h" in text
        assert "- Maximum posts per calendar day: 3" in text
        assert "- Allowed hours (soft hint): 8, 12, 18" in text
        assert "- Timezone: UTC" in text
