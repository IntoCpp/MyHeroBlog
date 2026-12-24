"""The comment-keeping save of project.yaml (design §18.5): comments, order, quotes and line
endings kept; invalid content never written."""

import pytest

from microblogger.common.errors import ConfigError, ValidationError
from microblogger.common.files import resolve_project_paths
from microblogger.common.project import load_project
from microblogger.common.project_writer import REMOVE, render_project, save_project


def _bytes(project_dir):
    return (project_dir / "project.yaml").read_bytes()


def test_a_save_without_change_keeps_the_file_byte_for_byte(project_dir):
    """Checks that the writer reproduces the sample project.yaml exactly: comments, key order,
    quotes, column alignment of end-of-line comments and CRLF line endings.

    Expected: the same bytes after save_project(path, {}).
    If it fails: the ruamel settings in project_writer._yaml() no longer match the file style,
    and every Save in the Project Manager would rewrite the whole file.
    """
    before = _bytes(project_dir)
    save_project(project_dir / "project.yaml", {})
    assert _bytes(project_dir) == before
    assert b"\r\n" in before


def test_a_change_keeps_the_comments_and_quotes_of_the_other_keys(project_dir):
    """Checks a typical form save: a nested value, a list and a character field change.

    Expected: the new values are read back by load_project; the comment on story_mode, the
    comment above publishing.origin and the quotes of story.title are still there; the new
    origin is written with quotes, like the old one; only the changed lines differ.
    If it fails: _merge_map() replaces whole sections, or _styled() lost the quote style.
    """
    path = project_dir / "project.yaml"
    before = path.read_text(encoding="utf-8").splitlines()
    config = save_project(
        path,
        {
            "publishing": {"origin": "2026-12-24T08:00:00Z"},
            "content": {"guidelines": ["Only one rule."]},
            "characters": [{"name": "Della Young"}],
        },
    )
    assert config.characters[0].name == "Della Young"
    reloaded = load_project(resolve_project_paths(project_dir))
    assert reloaded.publishing.origin.isoformat() == "2026-12-24T08:00:00+00:00"
    assert reloaded.content.guidelines == ["Only one rule."]

    text = path.read_text(encoding="utf-8")
    assert "story_mode: SS                          # SS | SM | MM" in text
    assert "# Wall-clock time zero. Entry due time = origin + publish_after." in text
    assert 'title: "The Gift of the Magi"' in text
    assert 'origin: "2026-12-24T08:00:00Z"' in text
    after = text.splitlines()
    changed = [line for line in after if line not in before]
    assert len(changed) == 3  # origin, the guideline, the name


def test_new_list_items_are_appended_and_remove_drops_a_key(project_dir):
    """Checks that a new character is appended after the existing one, that it can go with a
    mode change in the same save, and that REMOVE drops an optional key.

    Expected: story_mode MM with della then jim; no max_posts_per_calendar_day.
    If it fails: _merge_seq() does not append, or REMOVE is ignored.
    """
    jim = {"id": "jim", "name": "Jim", "handle_env": "BLUESKY_HANDLE_FOR_TES_B",
           "app_password_env": "BLUESKY_APP_PASSWORD_FOR_TES_B"}
    config = save_project(
        project_dir / "project.yaml",
        {"story_mode": "MM", "characters": [{}, jim],
         "schedule": {"max_posts_per_calendar_day": REMOVE}},
    )
    assert config.character_ids == ["della", "jim"]
    assert config.schedule.max_posts_per_calendar_day is None
    assert "max_posts_per_calendar_day" not in (project_dir / "project.yaml").read_text()


@pytest.mark.parametrize(
    "changes, error, message",
    [
        ({"story_mode": "MM"}, ConfigError, "at least two characters"),
        ({"publishing": {"catch_up_after": "30s"}}, ValidationError, "at least 1m"),
        ({"schema_version": 1}, ConfigError, "revision 3"),
        ({"characters": [{"handle_env": "not a name"}]}, ValidationError, "characters.0.handle_env"),
    ],
)
def test_invalid_content_is_not_written(project_dir, changes, error, message):
    """Checks GUI-22: Save validates the whole file with the tools' own checks before writing;
    on failure nothing is written and the message names the problem.

    Expected: the error of load_project, and the file unchanged.
    If it fails: save_project() writes before parse_project(), or checks less than the tools.
    """
    before = _bytes(project_dir)
    with pytest.raises(error, match=message):
        save_project(project_dir / "project.yaml", changes)
    assert _bytes(project_dir) == before
    assert not (project_dir / "project.yaml.tmp").exists()


def test_render_matches_the_file_for_a_lf_file(tmp_path, project_dir):
    """Checks that an LF file is written back with LF (line endings are the file's own).

    If it fails: save_project() converts LF files to CRLF.
    """
    path = project_dir / "project.yaml"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    save_project(path, {"verbose": True})
    assert b"\r\n" not in path.read_bytes()
    assert render_project(path) == path.read_text(encoding="utf-8")
