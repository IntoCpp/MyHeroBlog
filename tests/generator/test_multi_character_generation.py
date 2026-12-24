"""Multi-character generation (requirements MC-2, MC-13 to MC-23, design §16.3 and §16.4): stage 4
in MM mode, a character that joins later, the mode check, and regeneration by label."""

from datetime import datetime, timezone

import pytest
import yaml
from conftest import build_canned_payloads

from microblogger.common.errors import GenerationError
from microblogger.common.files import load_yaml
from microblogger.common.models import Chronicle, GenerationProgress
from microblogger.generator.pipeline import run_generator
from microblogger.generator.stages import BlogGeneration, Interaction, InteractionPlan

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
PART_CHARS = 4000  # the sample source is about 11,000 characters: three parts


def _character(cid, account, **extra):
    return {
        "id": cid,
        "name": cid.capitalize(),
        "identity": f"{cid} of the test story",
        "handle_env": f"BLUESKY_HANDLE_FOR_TES_{account}",
        "app_password_env": f"BLUESKY_APP_PASSWORD_FOR_TES_{account}",
        **extra,
    }


def _edit_project(project_dir, change):
    path = project_dir / "project.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _make_mm(project_dir, jim_label=None, parts=True):
    jim = _character("jim", "B", knows_at_start={"della": "his wife"})
    if jim_label:
        jim["regenerate"] = jim_label

    def change(data):
        data["story_mode"] = "MM"
        data["characters"] = [_character("della", "A", knows_at_start={"jim": "her husband"}),
                              jim]
        if parts:
            data["generation"]["batch_source_chars"] = PART_CHARS

    _edit_project(project_dir, change)


def _mm_payloads(characters=("della", "jim"), interactions=None):
    payloads = build_canned_payloads()
    entries = []
    for index, cid in enumerate(characters):
        entries.append({"entry_id": f"x-{index + 1}", "character": cid,
                        "publish_after": f"{index * 6}h", "text": f"{cid} writes."})
    payloads["blog_generation"] = BlogGeneration(entries=entries)
    payloads["interactions"] = InteractionPlan(interactions=interactions or [])
    return payloads


def _run(project_dir, runner, **kwargs):
    return run_generator(project_dir, runner, now=lambda: NOW, **kwargs)


def _chronicle(project_dir) -> Chronicle:
    return load_yaml(project_dir / "chronicle.yaml", Chronicle)


def _progress(project_dir) -> GenerationProgress:
    return load_yaml(project_dir / "generation-progress.yaml", GenerationProgress)


def test_stage_4_runs_only_in_mm_mode(story_dir, make_runner):
    """Checks MC-13: the interactions stage runs in MM mode and not in SS mode.

    Expected: SS calls three stages; MM calls four, the last one "interactions".
    If it fails: stages_for() (generator/stages.py) or the pipeline ignores the story mode.
    """
    ss = make_runner()
    _run(story_dir, ss)
    assert "interactions" not in ss.stage_names

    for made in ["chronicle.yaml", "generation-progress.yaml", *story_dir.glob("cache-*.yaml")]:
        (story_dir / made).unlink()  # what --redo-from 1 removes
    _make_mm(story_dir)
    mm = make_runner(_mm_payloads())
    _run(story_dir, mm)
    assert mm.stage_names[-1] == "interactions"
    assert len(mm.stage_names) == 4


def test_mm_part_has_posts_reactions_and_follows(story_dir, make_runner):
    """Checks MC-14 to MC-18 end to end: one MM part with a reply from stage 4, the like added
    for a mention, and the follows of characters who know each other at the start.

    Expected: della's and jim's posts; jim's reply to della's post; della likes jim's post
    because it mentions her; della and jim follow each other. The chronicle is valid.
    If it fails: the pipeline does not pass stage 4 through interactions.process(), or the
    chronicle builder maps the refs to the wrong entries.
    """
    _make_mm(story_dir)
    payloads = _mm_payloads(
        interactions=[Interaction(id="i-1", kind="reply", character="jim", target="p-1",
                                  text="Hold on, @{della}.")]
    )
    payloads["blog_generation"].entries[1].text = "Thinking of @{della}."
    _run(story_dir, make_runner(payloads))

    chronicle = _chronicle(story_dir)
    kinds = sorted((e.character, e.kind) for e in chronicle.entries)
    assert ("jim", "reply") in kinds
    assert ("della", "like") in kinds
    assert ("della", "follow") in kinds and ("jim", "follow") in kinds
    reply = next(e for e in chronicle.entries if e.kind == "reply")
    first = chronicle.entries[0]
    assert reply.target == first.entry_id and first.character == "della"
    assert _progress(story_dir).following == {"della": ["jim"], "jim": ["della"]}


def test_a_character_joins_at_the_next_part(story_dir, make_runner):
    """Checks MC-6: a character added to project.yaml writes from the next part on.

    Setup: part 1 with della and jim; stage 3 also returns a post for sofronie, who is not
    listed yet. Then sofronie is added and part 2 runs.
    Expected: no sofronie entry in part 1; at least one in part 2.
    If it fails: posts_from_blog() keeps posts of unlisted characters, or the pipeline does not
    read the character list at every part.
    """
    _make_mm(story_dir)
    payloads = _mm_payloads(characters=("della", "jim", "sofronie"))
    _run(story_dir, make_runner(payloads))
    assert {e.character for e in _chronicle(story_dir).entries} == {"della", "jim"}

    _edit_project(story_dir, lambda d: d["characters"].append(_character("sofronie", "C")))
    _run(story_dir, make_runner(payloads))
    assert "sofronie" in {e.character for e in _chronicle(story_dir).entries}


def test_a_changed_story_mode_is_refused(story_dir, make_runner):
    """Checks MC-2: the chronicle depends on the mode; a changed mode needs --redo-from 1.

    Expected: GenerationError naming --redo-from 1, and no AI call.
    If it fails: _check_mode() was removed; a part in the new mode would be appended to a
    chronicle made in the old one.
    """
    _run(story_dir, make_runner())
    _make_mm(story_dir)
    runner = make_runner(_mm_payloads())
    with pytest.raises(GenerationError, match="--redo-from 1"):
        _run(story_dir, runner)
    assert runner.calls == []


def test_regenerate_label_redoes_one_part_per_run_then_continues(story_dir, make_runner):
    """Checks MC-21 and MC-22: a new regenerate label makes the tool write that character
    again, one part per run; the label is then stored in the chronicle, and the next runs
    continue the story.

    Setup: two parts with jim labelled "v1" (stored at part 1). The label becomes "v2", and
    stage 3 now returns new text for jim.
    Expected: two runs regenerate (parts_run 0, only jim's text changes, della's posts are kept);
    the chronicle stores "v2"; the next run makes part 3. project.yaml is never written.
    If it fails: regeneration.pending() or run_step() (generator/regeneration.py) changed.
    """
    _make_mm(story_dir, jim_label="v1")
    _run(story_dir, make_runner(_mm_payloads()))
    _run(story_dir, make_runner(_mm_payloads()))
    assert _chronicle(story_dir).regenerated_labels() == {"jim": "v1"}
    della_before = [e.text for e in _chronicle(story_dir).entries if e.character == "della"]

    _make_mm(story_dir, jim_label="v2")
    project_text = (story_dir / "project.yaml").read_text(encoding="utf-8")
    new_text = _mm_payloads()
    new_text["blog_generation"].entries[1].text = "jim writes again."

    for run in (1, 2):
        result = _run(story_dir, make_runner(new_text))
        assert result.parts_run == 0, f"regeneration run {run}"
    chronicle = _chronicle(story_dir)
    assert chronicle.regenerated_labels() == {"jim": "v2"}
    assert {e.text for e in chronicle.entries if e.character == "jim" and e.kind == "post"} == {
        "jim writes again."
    }
    assert [e.text for e in chronicle.entries if e.character == "della"] == della_before
    assert _progress(story_dir).regenerations == []

    result = _run(story_dir, make_runner(new_text))
    assert result.parts_run == 1
    assert len(_progress(story_dir).parts) == 3
    assert (story_dir / "project.yaml").read_text(encoding="utf-8") == project_text


def test_a_disabled_character_gets_no_new_entries(story_dir, make_runner):
    """Checks MC-35: a disabled character is treated as not listed by the generator: no entries,
    and the knows_at_start entries about it are ignored.

    Setup: MM with della, jim and sofronie; sofronie is disabled; stage 3 also returns a post for
    her, and della's knows_at_start names her.
    Expected: no sofronie entry; nobody knows or follows sofronie; the part's characters are
    della and jim.
    If it fails: pipeline._load_config() lost its enabled_only() call.
    """
    _make_mm(story_dir)

    def add_sofronie(data):
        data["characters"][0]["knows_at_start"]["sofronie"] = "the wig seller"
        data["characters"].append(_character("sofronie", "C", enabled=False))

    _edit_project(story_dir, add_sofronie)
    _run(story_dir, make_runner(_mm_payloads(characters=("della", "jim", "sofronie"))))

    assert {e.character for e in _chronicle(story_dir).entries} == {"della", "jim"}
    progress = _progress(story_dir)
    assert "sofronie" not in progress.knowledge.get("della", {})
    assert all("sofronie" not in followed for followed in progress.following.values())
    assert progress.parts[0].characters == ["della", "jim"]
