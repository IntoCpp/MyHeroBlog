from pathlib import Path

import pytest

from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import resolve_project_paths
from microblogger.common.project import load_project
from microblogger.gui import forms


def _config(folder: Path):
    return load_project(resolve_project_paths(folder))


def test_every_field_has_a_help_text() -> None:
    """Every form field has a help text from the template's comments.

    Expected: Each field of the configuration and character forms finds a text.
    If it fails: forms.help_texts / help_for, docs/project_template.yaml comments.
    """
    helps = forms.help_texts()
    for fields in forms.SECTIONS.values():
        for field in fields:
            assert forms.help_for(helps, field.path), field.path
    for field in forms.CHARACTER_FIELDS:
        assert forms.help_for(helps, f"characters.{field.path}"), field.path


def test_unchanged_form_gives_no_change(project_dir: Path) -> None:
    """An unchanged form produces no change.

    Expected: changes() is empty.
    If it fails: forms.form_values / forms.changes round trip.
    """
    values = forms.form_values(_config(project_dir))
    assert forms.changes(values, dict(values)) == {}


def test_changed_fields_saved_with_comments(project_dir: Path) -> None:
    """Changed fields are converted and saved through the comment-keeping save.

    Expected: The new values load; the file's comments stay.
    If it fails: forms._from_form, common/project_writer.py.
    """
    path = project_dir / "project.yaml"
    before = forms.form_values(_config(project_dir))
    after = dict(before)
    after.update({
        "schedule.frequency": "6h",
        "content.guidelines": "One\n\nTwo",
        "schedule.max_posts_per_calendar_day": "",
        "publishing.dry_run": False,
    })
    changes = forms.changes(before, after)
    assert changes["schedule"]["frequency"] == "6h"
    assert changes["content"]["guidelines"] == ["One", "Two"]
    config = forms.save(path, changes)
    assert config.schedule.frequency.total_seconds() == 6 * 3600
    assert config.content.guidelines == ["One", "Two"]
    assert "# Wall-clock time zero" in path.read_text(encoding="utf-8")


def test_invalid_value_is_not_written(project_dir: Path) -> None:
    """An invalid value is refused by the tools' check.

    Expected: The error names the field; the file is unchanged.
    If it fails: forms.save, common/project.parse_project.
    """
    path = project_dir / "project.yaml"
    text = path.read_bytes()
    before = forms.form_values(_config(project_dir))
    after = dict(before, **{"publishing.catch_up_after": "10s"})
    with pytest.raises(MicroBloggerError, match="catch_up_after"):
        forms.save(path, forms.changes(before, after))
    assert path.read_bytes() == text


def test_character_edit_and_add(project_dir: Path) -> None:
    """A character is edited and a new one appended.

    Expected: The edit is saved; the new character is the second item.
    If it fails: forms.character_changes.
    """
    path = project_dir / "project.yaml"
    config = _config(project_dir)
    before = forms.character_values(config.characters[0])
    after = dict(before, enabled=True, identity="New identity", knows_at_start="jim: husband")
    saved = forms.save(path, forms.character_changes(config, 0, before, after))
    assert saved.characters[0].identity == "New identity"
    assert saved.characters[0].knows_at_start == {"jim": "husband"}
    # SS mode allows one enabled character: a second one is added disabled.
    new = dict(forms.empty_character(saved), id="jim", name="Jim", enabled=False,
               handle_env="MB_JIM_H", app_password_env="MB_JIM_P")
    saved = forms.save(path, forms.character_changes(saved, 1, {}, new))
    assert saved.character_ids == ["della", "jim"] and not saved.characters[1].enabled


def test_sm_account_edit_applies_to_all(tmp_path: Path) -> None:
    """In SM mode a new character copies the account and an account edit applies to all.

    Expected: Every character has the new handle variable.
    If it fails: forms.empty_character / character_changes (SM branch).
    """
    from conftest import project_data, write_project

    write_project(tmp_path, project_data("SM"))
    (tmp_path / "TheGiftOfTheMagi.txt").write_text("Della and Jim", encoding="utf-8")
    config = _config(tmp_path)
    new = forms.empty_character(config)
    assert new["handle_env"] == config.characters[0].handle_env
    before = forms.character_values(config.characters[1])
    changes = forms.character_changes(config, 1, before, dict(before, handle_env="MB_NEW"))
    saved = forms.save(tmp_path / "project.yaml", changes)
    assert {c.handle_env for c in saved.characters} == {"MB_NEW"}


def test_change_warnings(project_dir: Path) -> None:
    """Save warnings for story mode, model, story id and character id (GUI-23).

    Expected: Four warnings, the last naming unpublished entries.
    If it fails: forms.change_warnings.
    """
    old = _config(project_dir)
    new = old.model_copy(deep=True)
    new.story_mode = "SM"
    new.story.id = "other"
    new.generation.models.blog_generation = "gpt-5"
    new.characters[0].id = "dell"
    warnings = forms.change_warnings(old, new, {"della"})
    assert len(warnings) == 4 and "no longer published" in warnings[3]


def test_name_check() -> None:
    """The name check ignores case and apostrophe style.

    Expected: Names in the text are found, others not.
    If it fails: forms.name_in_source / _normalize.
    """
    source = "It was D\u2019Artagnan who spoke to DELLA."
    assert forms.name_in_source("d'artagnan", source)
    assert forms.name_in_source("Della", source)
    assert not forms.name_in_source("Jim", source)


def test_next_regenerate_label() -> None:
    """The next regenerate label is the next free vN.

    Expected: v1, v4, v1.
    If it fails: forms.next_regenerate_label.
    """
    assert forms.next_regenerate_label(None) == "v1"
    assert forms.next_regenerate_label("v2", "v3") == "v4"
    assert forms.next_regenerate_label("custom") == "v1"


def test_identity_summary_profile_url_and_option_bullets() -> None:
    """Characters list summary, Bluesky profile link, story-mode help as bullets.

    Expected: short identities kept, long ones cut at a word; a link only for a bsky.social
    handle; one bullet per mode.
    If it fails: forms.identity_summary / profile_url / option_bullets.
    """
    assert forms.identity_summary("  A  young\nwife ") == "A young wife"
    long = forms.identity_summary("word " * 100, max_chars=20)
    assert long.endswith("...") and len(long) <= 23
    assert forms.profile_url("https://bsky.social", "@della.bsky.social") == (
        "https://bsky.app/profile/della.bsky.social"
    )
    assert forms.profile_url("https://bsky.social", "") is None
    assert forms.profile_url("https://pds.example.org", "della.example.org") is None
    text = forms.option_bullets("Intro. SS: one. SM: two. MM: three.", ("SS", "SM", "MM"))
    assert text.splitlines() == [
        "Intro.",
        "",
        "- **SS**: one.",
        "- **SM**: two.",
        "- **MM**: three.",
    ]
