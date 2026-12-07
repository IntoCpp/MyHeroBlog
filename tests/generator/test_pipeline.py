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
    """Checks a complete generator run on the sample project with a fake AI.

    Expected: the three stages run in order, the chronicle has entries e-0001 to e-0003, the
    story id and time come from the request and the clock, and every stage cache file is written.
    If it fails: the pipeline stops early, skips a stage, or a file is written under another name.
    """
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
    """Checks that chronicle.yaml on disk is exactly the chronicle the run returns.

    Expected: loading the file gives an equal Chronicle.
    If it fails: the file is written from different data than the one validated, or the
    save or load round trip loses a field.
    """
    chronicle = _run(project_dir, fake_runner)

    assert load_yaml(project_dir / "chronicle.yaml", Chronicle) == chronicle


def test_second_run_uses_only_the_cache(project_dir, make_runner):
    """Checks that with all caches present, a second run makes no AI call (SG-26).

    Expected: the fake runner is never called and the chronicle still has three entries.
    If it fails: the cache is not read, so every run would spend money on the AI again.
    """
    _run(project_dir, make_runner())

    second = make_runner()
    chronicle = _run(project_dir, second)

    assert second.calls == []
    assert len(chronicle.entries) == 3


def test_deleting_one_cache_reruns_only_that_stage(project_dir, make_runner):
    """Checks that removing one cache file redoes only that stage (SG-25, SG-26).

    Expected: only blog_generation is called again.
    If it fails: caches are not checked one stage at a time, so a fix to one stage would cost
    a full rerun.
    """
    _run(project_dir, make_runner())
    (project_dir / "cache-blog-generation.yaml").unlink()

    rerun = make_runner()
    _run(project_dir, rerun)

    assert rerun.stage_names == ["blog_generation"]


def test_later_stages_receive_earlier_outputs_and_stage_one_gets_the_source(project_dir, fake_runner):
    """Checks what text each stage gets. Only stage 1 receives the source document; each later
    stage receives the outputs of the earlier stages.

    Expected: "Source text:" and a long line from the source appear in stage 1 only; stages 2
    and 3 include the earlier stage outputs.
    If it fails: build_stage_input() sends the wrong material, which would make the AI write
    from the wrong context or repeat the whole source at every stage.
    """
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
    """Checks that each stage uses the model set for it in generation-request.yaml.

    Setup: stage 1 and stage 3 get different models in the request. Expected: each stage
    passes its own model; stage 2 keeps the default gpt-4o.
    If it fails: the model is read from the wrong key, or the defaults are not applied.
    """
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
    """Checks that the story-planning cache file records the model and the settings used, so a
    result can be traced later (SG-12).

    Expected: the file contains "model: gpt-4o" and the fake settings.
    If it fails: write_cache() is not given the model or parameters from the stage result.
    """
    _run(project_dir, fake_runner)

    text = (project_dir / "cache-story-planning.yaml").read_text(encoding="utf-8")
    assert "model: gpt-4o" in text
    assert "fake: true" in text


def test_stage_failure_keeps_the_old_chronicle_and_the_earlier_cache(project_dir, make_runner):
    """Checks that a failing stage stops the run without touching chronicle.yaml, and keeps the
    cache of the stages that succeeded (ERR-3).

    Setup: story_planning fails. Expected: GenerationError, the old chronicle is unchanged,
    cache-chapter-analysis exists, cache-story-planning does not.
    If it fails: a partial run overwrites the chronicle, or a failed stage leaves a cache file
    that would be reused as if it were good.
    """
    chronicle_path = project_dir / "chronicle.yaml"
    before = chronicle_path.read_text(encoding="utf-8")

    with pytest.raises(GenerationError, match="fake failure in stage story_planning"):
        _run(project_dir, make_runner(fail_on="story_planning"))

    assert chronicle_path.read_text(encoding="utf-8") == before
    assert (project_dir / "cache-chapter-analysis.yaml").is_file()
    assert not (project_dir / "cache-story-planning.yaml").exists()


def test_run_after_a_failure_resumes_at_the_failed_stage(project_dir, make_runner):
    """Checks that after a failure, the next run starts at the failed stage and does not
    repeat the stages that already succeeded.

    Expected: the second run calls story_planning and blog_generation only.
    If it fails: the caches are not used on the next run, so finished stages cost AI calls again.
    """
    with pytest.raises(GenerationError):
        _run(project_dir, make_runner(fail_on="story_planning"))

    resumed = make_runner()
    _run(project_dir, resumed)

    assert resumed.stage_names == ["story_planning", "blog_generation"]


def test_invalid_generated_chronicle_is_not_written(project_dir, make_runner, canned_payloads):
    """Checks that the final validation blocks a chronicle that breaks a rule, and that nothing
    is written when it does (ERR-3).

    Setup: the AI's first post is at offset 1h, not 0s. Expected: GenerationError naming the
    rule, and chronicle.yaml unchanged.
    If it fails: validate_chronicle() is skipped, or the chronicle is written before validation.
    """
    canned_payloads["blog_generation"] = BlogGeneration(
        entries=[ChronicleEntry(entry_id="e-0001", publish_after="1h", text="Too late to start.")]
    )
    chronicle_path = project_dir / "chronicle.yaml"
    before = chronicle_path.read_text(encoding="utf-8")

    with pytest.raises(GenerationError, match="must have publish_after 0s"):
        _run(project_dir, make_runner(payloads=canned_payloads))

    assert chronicle_path.read_text(encoding="utf-8") == before


def test_empty_generation_is_refused_and_keeps_the_old_chronicle(project_dir, make_runner, canned_payloads):
    """Checks that an AI result with no posts is refused, and the old chronicle is kept.

    Expected: GenerationError "has no entries", and chronicle.yaml unchanged.
    If it fails: an empty story would replace a good chronicle.
    """
    canned_payloads["blog_generation"] = BlogGeneration(entries=[])
    chronicle_path = project_dir / "chronicle.yaml"
    before = chronicle_path.read_text(encoding="utf-8")

    with pytest.raises(GenerationError, match="has no entries"):
        _run(project_dir, make_runner(payloads=canned_payloads))

    assert chronicle_path.read_text(encoding="utf-8") == before


def test_research_flag_is_refused_until_it_exists(project_dir, fake_runner):
    """Checks that allow_research: true is refused, not silently ignored, because web research
    is not built yet.

    Expected: GenerationError saying research is not available, and no AI call is made.
    If it fails: the run would go ahead as if research were off, or research may mix in facts
    that are not in the source.
    """
    request_path = project_dir / "generation-request.yaml"
    request_path.write_text(
        request_path.read_text(encoding="utf-8").replace("allow_research: false", "allow_research: true"),
        encoding="utf-8",
    )

    with pytest.raises(GenerationError, match="web research is not available yet"):
        _run(project_dir, fake_runner)
    assert fake_runner.calls == []


def test_missing_source_document_is_reported(project_dir, fake_runner):
    """Checks that a missing source document stops the run before any AI call (ERR-2).

    Expected: FileMissingError "source document not found", and no stage runs.
    If it fails: the source is read after the stages start, which wastes an AI call.
    """
    (project_dir / "TheGiftOfTheMagi.txt").unlink()

    with pytest.raises(FileMissingError, match="source document not found"):
        _run(project_dir, fake_runner)
    assert fake_runner.calls == []


def test_every_stage_receives_the_schedule_and_the_writing_style(project_dir, fake_runner):
    """Checks that every stage's input includes the schedule and the writing style from the
    request. The stage prompts depend on these (SG-7, SG-13).

    Expected: each stage's input contains the writing style, the frequency, the daily cap, the
    allowed hours and the timezone, as they appear in the sample request.
    If it fails: _request_lines() in pipeline.py dropped a field, or the format changed. The
    prompts would then plan the schedule without the operator's constraints.
    """
    _run(project_dir, fake_runner)

    for _, _, text in fake_runner.calls:
        assert "Writing style: Warm, impulsive, intimate" in text
        assert "- Frequency (time between posts): 12h" in text
        assert "- Maximum posts per calendar day: 3" in text
        assert "- Allowed hours (soft hint): 8, 12, 18" in text
        assert "- Timezone: UTC" in text
