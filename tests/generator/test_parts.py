"""Multi-part generation: batching, resume, redo, hand edits and the guards (batch design)."""

from datetime import datetime, timezone
from datetime import timedelta

import pytest

from microblogger.common.errors import GenerationError, ValidationError
from microblogger.common.files import load_yaml, save_yaml_atomic
from microblogger.common.models import Chronicle, GenerationProgress
from microblogger.generator import pipeline
from microblogger.generator.pipeline import run_generator

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
PARTS_PER_TEST = 4000  # source characters per part; the sample source is about 11,000


def _small_parts(project_dir, chars=PARTS_PER_TEST):
    """Set a small batch_source_chars in the sample request, so the story takes several parts."""
    request_path = project_dir / "project.yaml"
    text = request_path.read_text(encoding="utf-8")
    assert "  allow_research: false" in text
    text = text.replace(
        "  allow_research: false",
        f"  allow_research: false\n  batch_source_chars: {chars}",
    )
    request_path.write_text(text, encoding="utf-8")


def _run(project_dir, runner, **kwargs):
    return run_generator(project_dir, runner, now=lambda: NOW, **kwargs)


def _progress(project_dir) -> GenerationProgress:
    return load_yaml(project_dir / "generation-progress.yaml", GenerationProgress)


def _chronicle(project_dir) -> Chronicle:
    return load_yaml(project_dir / "chronicle.yaml", Chronicle)


def _run_to_the_end(project_dir, make_runner):
    """Run parts until the story is complete. Returns the number of parts made."""
    parts = 0
    while True:
        result = _run(project_dir, make_runner())
        parts += result.parts_run
        if result.complete:
            return parts


def test_one_run_writes_one_part_and_stops(story_dir, make_runner):
    """Checks that one run processes one part only and records where it stopped.

    Setup: a small batch size, so the sample source needs several parts.
    Expected: the first run reports not complete, one part run, the progress offset is the end of
    the part, and the next part starts exactly there.
    If it fails: one run processes the whole source, or the offset is not kept for the next run.
    """
    _small_parts(story_dir)

    result = _run(story_dir, make_runner())

    assert result.complete is False
    assert result.parts_run == 1
    progress = _progress(story_dir)
    assert len(progress.parts) == 1
    assert progress.source_offset == progress.parts[0].source_end
    assert 0 < progress.source_offset < progress.source_length


def test_parts_cover_the_source_in_order_without_gaps(story_dir, make_runner):
    """Checks that the parts are contiguous: each starts where the previous one ended, and the
    last one reaches the end of the source.

    Expected: parts are numbered 1..N, starts and ends line up, and the final part is complete.
    If it fails: a paragraph is skipped or read twice between parts.
    """
    _small_parts(story_dir)
    total = _run_to_the_end(story_dir, make_runner)

    progress = _progress(story_dir)
    assert total > 1
    assert [record.part for record in progress.parts] == list(range(1, total + 1))
    for previous, current in zip(progress.parts, progress.parts[1:]):
        assert current.source_start == previous.source_end
    assert progress.complete is True
    assert progress.parts[-1].source_end == progress.source_length


def test_entry_ids_are_unique_and_offsets_continue_across_parts(story_dir, make_runner):
    """Checks the chronicle that several parts make together.

    Setup: each part's runner output starts at 0s with ids e-0001..e-0003. Expected: the ids run
    on without repeats, and each part's first post comes one frequency step (12h) after the
    previous part's last post. Offsets never decrease.
    If it fails: the Blogger would see duplicate ids, or posts that go back in time.
    """
    _small_parts(story_dir)
    _run_to_the_end(story_dir, make_runner)

    chronicle = _chronicle(story_dir)
    ids = [entry.entry_id for entry in chronicle.entries]
    assert len(ids) == len(set(ids))
    assert ids[:3] == ["e-0001", "e-0002", "e-0003"]
    offsets = [entry.publish_after for entry in chronicle.entries]
    assert offsets == sorted(offsets)
    assert offsets[3] == offsets[2] + timedelta(hours=12)


def test_later_parts_receive_the_story_so_far(story_dir, make_runner):
    """Checks that the second part's stage 1 input carries the running summary and the last posts.

    Expected: "Story so far" with the summary and "Last posts already in the chronicle" appear in
    the second part's chapter-analysis input, and not in the first part's.
    If it fails: the rolling context is lost between parts, so later parts would not follow the
    story.
    """
    _small_parts(story_dir)
    first = make_runner()
    _run(story_dir, first)
    second = make_runner()
    _run(story_dir, second)

    first_stage_one = first.calls[0][2]
    second_stage_one = second.calls[0][2]
    assert "Story so far:" not in first_stage_one
    assert "Story so far:" in second_stage_one
    assert "Running summary: Della looks for a gift for Jim on Christmas Eve." in second_stage_one
    assert "Last posts already in the chronicle:" in second_stage_one
    assert "Plan of the previous part" in second.calls[1][2]


def test_finished_part_caches_are_not_repeated_by_a_later_run(story_dir, make_runner):
    """Checks that a finished part is never generated again by a later run.

    Expected: after the story is complete, a further run calls no stage.
    If it fails: each run would spend AI calls on parts that are already in the chronicle.
    """
    _small_parts(story_dir)
    _run_to_the_end(story_dir, make_runner)

    later = make_runner()
    result = _run(story_dir, later)

    assert later.calls == []
    assert result.complete is True


def test_redo_from_regenerates_that_part_and_later_ones_only(story_dir, make_runner):
    """Checks --redo-from N: parts N and later are made again, earlier ones are kept.

    Setup: a complete story of several parts, then redo from part 2. Expected: part 1's caches and
    entries stay; parts 2 and later run again, and the chronicle ends with the same number of
    parts as before with unique ids.
    If it fails: the redo keeps stale posts, or repeats the part 1 AI calls.
    """
    _small_parts(story_dir)
    total = _run_to_the_end(story_dir, make_runner)
    part_one_entries = list(_chronicle(story_dir).entries[:3])

    runners = _run_redo_to_the_end(story_dir, make_runner, from_part=2)

    names = [name for runner in runners for name in runner.stage_names]
    assert len(names) == 3 * (total - 1)
    assert names[:3] == ["chapter_analysis", "story_planning", "blog_generation"]
    chronicle = _chronicle(story_dir)
    assert chronicle.entries[:3] == part_one_entries
    ids = [entry.entry_id for entry in chronicle.entries]
    assert len(ids) == len(set(ids))
    assert (story_dir / "cache-part-001-blog-generation.yaml").is_file()


def _run_redo_to_the_end(project_dir, make_runner, from_part):
    """Redo from a part, then run until complete. Returns the runner of each run, in order."""
    runners = [make_runner()]
    result = _run(project_dir, runners[0], redo_from=from_part)
    while not result.complete:
        runners.append(make_runner())
        result = _run(project_dir, runners[-1])
    return runners


def test_redo_from_1_starts_the_story_again(story_dir, make_runner):
    """Checks that redo from part 1 starts the story over: the chronicle is removed and the
    story is generated from the beginning, with ids from e-0001.

    Expected: after the redo the chronicle has the same number of entries as one full story, and
    the first id is e-0001.
    If it fails: the old entries stay and the new ones are appended after them.
    """
    _small_parts(story_dir)
    _run_to_the_end(story_dir, make_runner)
    full = len(_chronicle(story_dir).entries)

    _run_redo_to_the_end(story_dir, make_runner, from_part=1)

    chronicle = _chronicle(story_dir)
    assert len(chronicle.entries) == full
    assert chronicle.entries[0].entry_id == "e-0001"


def test_redo_from_out_of_range_is_refused(story_dir, make_runner):
    """Checks that --redo-from with a part that does not exist is refused, and nothing is deleted.

    Expected: GenerationError naming the range, and the caches are still there.
    If it fails: a wrong number deletes finished work.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())

    with pytest.raises(GenerationError, match="choose a number from 1 to 1"):
        _run(story_dir, make_runner(), redo_from=5)
    assert (story_dir / "cache-part-001-chapter-analysis.yaml").is_file()


def test_hand_edits_to_the_chronicle_are_kept_when_a_part_is_added(story_dir, make_runner):
    """Checks that the operator's edits to chronicle.yaml survive the next part (operator answer 3).

    Expected: a changed post text is still there after the next run appends a part.
    If it fails: the tool overwrites the file from its own copy and loses the operator's work.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    path = story_dir / "chronicle.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("One dollar and eighty-seven cents.", "EDITED BY OPERATOR."), encoding="utf-8")

    _run(story_dir, make_runner())

    assert "EDITED BY OPERATOR." in (story_dir / "chronicle.yaml").read_text(encoding="utf-8")


def test_broken_hand_edit_stops_the_run_before_any_ai_call(story_dir, make_runner):
    """Checks that a chronicle the format check refuses stops the run before any AI call.

    Setup: the operator makes an offset go backwards. Expected: GenerationError naming the rule,
    and no stage runs.
    If it fails: money is spent on a part that cannot be written.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    path = story_dir / "chronicle.yaml"
    chronicle = load_yaml(path, Chronicle)
    chronicle.entries[2].publish_after = timedelta(hours=1)  # 0s, 12h, then 1h: goes back
    save_yaml_atomic(path, chronicle)

    runner = make_runner()
    with pytest.raises(ValidationError, match="offsets must not decrease"):
        _run(story_dir, runner)
    assert runner.calls == []


def test_changed_source_document_is_refused(story_dir, make_runner):
    """Checks that a source document that changed since the story started is refused.

    Expected: GenerationError saying the source changed, and no AI call.
    If it fails: the offsets point at different text, so the story would skip or repeat parts.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    source = story_dir / "TheGiftOfTheMagi.txt"
    source.write_text(source.read_text(encoding="utf-8") + "\nAn extra line.", encoding="utf-8")

    runner = make_runner()
    with pytest.raises(GenerationError, match="source document changed"):
        _run(story_dir, runner)
    assert runner.calls == []


def test_changed_model_is_refused_until_allowed(story_dir, make_runner):
    """Checks the mixed-settings guard (operator answer 6).

    Setup: part 1 ran with gpt-4o; the request now names another blog model. Expected: the run is
    refused with a message that names the change, and no AI call is made. With
    allow_mixed_settings=True the run goes ahead and the new part records the new model.
    If it fails: a story silently mixes two models or prompts.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    request_path = story_dir / "project.yaml"
    request_path.write_text(
        request_path.read_text(encoding="utf-8").replace(
            'blog_generation: "gpt-4o"', 'blog_generation: "model-c"'
        ),
        encoding="utf-8",
    )

    refused = make_runner()
    with pytest.raises(GenerationError, match="blog_generation model gpt-4o -> model-c"):
        _run(story_dir, refused)
    assert refused.calls == []

    allowed = make_runner()
    _run(story_dir, allowed, allow_mixed_settings=True)
    assert allowed.calls
    assert _progress(story_dir).parts[-1].models["blog_generation"] == "model-c"


def test_chronicle_without_progress_is_refused(project_dir, make_runner):
    """Checks that a chronicle the generator did not make in batches is not extended.

    Setup: the sample folder as shipped has chronicle.yaml and no progress file (like a chronicle
    from before batching). Expected: GenerationError telling the operator to move it aside; no AI
    call.
    If it fails: the new part would be appended to a story whose progress is unknown.
    """
    _small_parts(project_dir)
    runner = make_runner()

    with pytest.raises(GenerationError, match="records no part"):
        _run(project_dir, runner)
    assert runner.calls == []


def test_missing_chronicle_with_recorded_parts_is_refused(story_dir, make_runner):
    """Checks that a deleted chronicle is not silently rebuilt when parts are recorded.

    Expected: GenerationError saying the chronicle is missing, and no AI call.
    If it fails: a part with no earlier entries would start the story over at the wrong offset.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    (story_dir / "chronicle.yaml").unlink()

    runner = make_runner()
    with pytest.raises(GenerationError, match="chronicle.yaml is missing"):
        _run(story_dir, runner)
    assert runner.calls == []


def _crash_before_progress_is_saved(monkeypatch, project_dir, runner):
    """Run one part, but fail the progress write, as a crash right after the chronicle write."""

    real_save = pipeline.save_yaml_atomic

    def save(path, model):
        if path.name == "generation-progress.yaml":
            raise RuntimeError("simulated crash")
        real_save(path, model)

    monkeypatch.setattr(pipeline, "save_yaml_atomic", save)
    with pytest.raises(RuntimeError, match="simulated crash"):
        _run(project_dir, runner)
    monkeypatch.setattr(pipeline, "save_yaml_atomic", real_save)


def test_part_written_but_not_recorded_is_made_again_from_its_caches(
    story_dir, make_runner, monkeypatch
):
    """Checks the crash window between the chronicle write and the progress write (design §9).

    Setup: part 1 runs normally; part 2 writes the chronicle, then "crashes" before the progress
    is saved. Expected: the next run removes part 2 from the chronicle, makes it again from its
    caches with no AI call, and the chronicle then has the same entries as a run without a crash
    (no part appended twice). The progress file records 2 parts.
    If it fails: the startup check no longer reads generator.last_part, and part 2 is appended a
    second time.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    _crash_before_progress_is_saved(monkeypatch, story_dir, make_runner())
    assert _chronicle(story_dir).generator["last_part"]["part"] == 2
    assert len(_progress(story_dir).parts) == 1

    after_crash = make_runner()
    _run(story_dir, after_crash)

    assert after_crash.calls == []
    progress = _progress(story_dir)
    assert len(progress.parts) == 2
    chronicle = _chronicle(story_dir)
    ids = [entry.entry_id for entry in chronicle.entries]
    assert len(ids) == len(set(ids)) == 6
    assert chronicle.generator["last_part"] == {"part": 2, "offset_base": "36h"}
    assert chronicle.generator["notes"].count("part 2:") == 1


def test_first_part_written_but_not_recorded_is_made_again(story_dir, make_runner, monkeypatch):
    """Checks the crash window on the first part, when there is no progress file at all.

    Expected: the next run does not refuse the folder ("records no part"); it removes the
    chronicle, makes part 1 again from its caches with no AI call, and records it.
    If it fails: the operator would have to move chronicle.yaml aside by hand after a crash.
    """
    _small_parts(story_dir)
    _crash_before_progress_is_saved(monkeypatch, story_dir, make_runner())
    assert not (story_dir / "generation-progress.yaml").exists()

    after_crash = make_runner()
    _run(story_dir, after_crash)

    assert after_crash.calls == []
    assert len(_progress(story_dir).parts) == 1
    assert [e.entry_id for e in _chronicle(story_dir).entries] == ["e-0001", "e-0002", "e-0003"]


def test_chronicle_ahead_by_more_than_one_part_is_refused(story_dir, make_runner):
    """Checks that a chronicle and a progress file from different moments are not repaired.

    Setup: the chronicle says it ends with part 3, the progress file records 1 part.
    Expected: GenerationError naming both counts, and no AI call.
    If it fails: the repair would guess and cut entries that may be the operator's.
    """
    _small_parts(story_dir)
    _run(story_dir, make_runner())
    chronicle = _chronicle(story_dir)
    chronicle.generator["last_part"]["part"] = 3
    save_yaml_atomic(story_dir / "chronicle.yaml", chronicle)

    runner = make_runner()
    with pytest.raises(GenerationError, match="ends with part 3, but .* records 1 part"):
        _run(story_dir, runner)
    assert runner.calls == []


def test_redo_from_keeps_the_last_part_record_of_the_chronicle(story_dir, make_runner):
    """Checks that --redo-from 2 leaves the chronicle saying it ends with part 1.

    Expected: after the rewind (with the run of part 2 refused by a stage failure, so nothing is
    appended), generator.last_part is part 1, starting at 0s.
    If it fails: the next run would take the cut chronicle for a crash and refuse or repair it.
    """
    _small_parts(story_dir)
    _run_to_the_end(story_dir, make_runner)

    with pytest.raises(GenerationError):
        _run(story_dir, make_runner(fail_on="chapter_analysis"), redo_from=2)

    assert _chronicle(story_dir).generator["last_part"] == {"part": 1, "offset_base": "0s"}
    assert len(_progress(story_dir).parts) == 1


def _set_start_marker(story_dir, marker):
    """Add source.start_marker to the sample request, under source: after document_path."""
    request_path = story_dir / "project.yaml"
    text = request_path.read_text(encoding="utf-8")
    anchor = 'document_path: "./TheGiftOfTheMagi.txt"'
    assert text.count(anchor) == 1
    request_path.write_text(
        text.replace(anchor, anchor + '\n  start_marker: "' + marker + '"'), encoding="utf-8"
    )


def test_start_marker_leaves_out_the_text_before_it(story_dir, make_runner):
    """Checks source.start_marker: the story is read from the marker on, and the progress file
    records the length of the trimmed text.

    Setup: a preface is put in front of the sample story, and the marker is the story's opening
    sentence. Expected: the stage-1 input starts at the marker and does not contain the preface;
    the recorded source length is the trimmed length.
    If it fails: the preface would be read and paid for, and the offsets would not match the text
    that the next run reads.
    """
    source = story_dir / "TheGiftOfTheMagi.txt"
    text = source.read_text(encoding="utf-8")
    marker = "One dollar and eighty-seven cents"  # first occurrence is the opening sentence
    preface = "A preface that must not be read.\n\n"
    source.write_text(preface + text, encoding="utf-8")
    _set_start_marker(story_dir, marker)

    runner = make_runner()
    _run(story_dir, runner)

    stage_one = runner.calls[0][2]
    assert "A preface that must not be read." not in stage_one
    assert marker in stage_one
    progress = _progress(story_dir)
    assert progress.source_length == len(text) - text.index(marker)


def test_missing_start_marker_is_refused_before_any_ai_call(story_dir, make_runner):
    """Checks that a start marker that is not in the source stops the run before any AI call.

    Expected: GenerationError naming the marker, and no stage runs.
    If it fails: a typo in the marker would silently read the whole source, or spend money first.
    """
    _set_start_marker(story_dir, "No such line")
    runner = make_runner()

    with pytest.raises(GenerationError, match="start_marker was not found"):
        _run(story_dir, runner)
    assert runner.calls == []


@pytest.mark.parametrize(
    "language, expected, absent",
    [
        ("source", "in the language of the source text", "Language: source"),
        ("fr", "Language: fr", "language of the source text"),
    ],
)
def test_language_line_of_every_stage(story_dir, fake_runner, language, expected, absent):
    """Checks SG-27: content.language "source" tells every stage to write in the language of the
    source text; a language code is passed as before.

    Expected: every stage request contains the expected line and not the other form.
    If it fails: part_runner._language_line() lost a branch, and posts could come out in the
    wrong language.
    """
    path = story_dir / "project.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace('language: "en"', f'language: "{language}"'),
        encoding="utf-8",
    )
    run_generator(story_dir, fake_runner, now=lambda: NOW)
    for _, _, user_input in fake_runner.calls:
        assert expected in user_input and absent not in user_input


def _posts(*offsets, reactions=()):
    from microblogger.common.models import ChronicleEntry

    entries = [ChronicleEntry(entry_id=f"e-{i}", character="della", publish_after=offset,
                              text="x") for i, offset in enumerate(offsets)]
    for i, offset in enumerate(reactions):
        entries.append(ChronicleEntry(entry_id=f"r-{i}", character="jim", kind="like",
                                      publish_after=offset, target="e-0"))
    return entries


@pytest.mark.parametrize(
    "offsets, reactions, expected",
    [
        (("0s", "4h", "8h", "12h"), (), 60),  # posts every 4 hours: capped at 60
        (("0s", "20m", "40m", "60m"), (), 10),  # every 20 minutes: half is 10
        (("0s", "14m"), (), 5),  # half of 14 is 7, rounded down to 5
        (("0s", "2m"), (), 5),  # never below 5
        (("0s",), (), 60),  # one post: 60
        (("0s", "4h"), ("1m", "2m"), 60),  # reactions are ignored
    ],
)
def test_suggested_check_interval(offsets, reactions, expected):
    """Checks the rule of SG-28: half the 10th-percentile gap between posts, rounded down to 5
    minutes, between 5 and 60.

    If it fails: chronicle_builder.suggested_check_interval() no longer follows design §18.4.
    """
    from microblogger.generator.chronicle_builder import suggested_check_interval

    assert suggested_check_interval(_posts(*offsets, reactions=reactions)) == expected


def test_nearest_rank_percentile_uses_the_smallest_tenth_of_the_gaps():
    """Checks the percentile method (nearest rank, design §18.4): with 11 gaps, the 2nd smallest
    gap is used, so one short gap among long ones does not decide alone.

    Setup: one 10-minute gap, then 10 gaps of 2 hours. Expected: 60 (half of 2 hours, capped).
    """
    from microblogger.generator.chronicle_builder import suggested_check_interval

    offsets = ["0s", "10m"] + [f"{10 + 120 * k}m" for k in range(1, 11)]
    assert suggested_check_interval(_posts(*offsets)) == 60


def test_generated_chronicle_records_the_suggested_interval(story_dir, fake_runner):
    """Checks that mb-generate stores suggested_check_interval in the chronicle's generator block
    (SG-28), readable through Chronicle.suggested_check_interval().

    If it fails: _chronicle_data() lost the call; the app and the script could not show it.
    """
    run_generator(story_dir, fake_runner, now=lambda: NOW)
    chronicle = load_yaml(story_dir / "chronicle.yaml", Chronicle)
    assert chronicle.suggested_check_interval() in range(5, 61)


def test_generation_blockers_report_what_the_generator_would_refuse(story_dir, fake_runner):
    """Checks the public guard for the Project Manager (design §17.1): it reports a changed
    model and a changed story mode, the same causes run_generator refuses, without raising.

    Expected: no reason after a normal part; one reason naming the model after a model change;
    a mode reason after a mode change.
    If it fails: the app would show "generation blocked" for the wrong reasons.
    """
    from microblogger.common.files import resolve_project_paths
    from microblogger.common.project import load_project
    from microblogger.generator.pipeline import generation_blockers

    run_generator(story_dir, fake_runner, now=lambda: NOW)
    progress = load_yaml(story_dir / "generation-progress.yaml", GenerationProgress)
    chronicle = load_yaml(story_dir / "chronicle.yaml", Chronicle)
    config = load_project(resolve_project_paths(story_dir))
    assert generation_blockers(progress, chronicle, config) == []

    changed = config.model_copy(deep=True)
    changed.generation.models.story_planning = "gpt-6-luna"
    reasons = generation_blockers(progress, chronicle, changed)
    assert len(reasons) == 1 and "story_planning model gpt-4o -> gpt-6-luna" in reasons[0]
    assert "story_mode changed" in generation_blockers(None, chronicle, changed.model_copy(
        update={"story_mode": "SM"}))[0]
