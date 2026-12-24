"""docs/project_template.yaml (design §18.10): valid as it is and once filled, and documented."""

import re
import shutil
from pathlib import Path

from microblogger.common.files import resolve_project_paths
from microblogger.common.models import ProjectConfig
from microblogger.common.project import load_project
from microblogger.common.project_writer import save_project

TEMPLATE = Path(__file__).resolve().parents[2] / "docs" / "project_template.yaml"
KEY = re.compile(r"^(?P<indent>\s*)(?:- )?(?P<key>[a-z_]+):")
# Sub-keys documented by the comment of their parent (one model per stage).
DOCUMENTED_BY_PARENT = {"chapter_analysis", "story_planning", "blog_generation", "interactions"}


def _copy(tmp_path) -> Path:
    shutil.copy(TEMPLATE, tmp_path / "project.yaml")
    return tmp_path


def test_template_loads_as_it_is_with_safe_defaults(tmp_path):
    """Checks that a project made from the template loads at once (GUI-4, GUI-22), with the
    defaults of design §18.10.

    Expected: SS with one character; dry_run true; no origin; auto_continue false; language
    "source"; catch-up 30m / 10m; every character enabled.
    If it fails: the template has an invalid value or a changed default.
    """
    config = load_project(resolve_project_paths(_copy(tmp_path)))
    assert config.story_mode == "SS" and len(config.characters) == 1
    assert config.publishing.dry_run is True and config.publishing.origin is None
    assert config.auto_continue is False
    assert config.content.language == "source"
    assert str(config.publishing.catch_up_after) == "0:30:00"
    assert str(config.publishing.catch_up_spacing) == "0:10:00"
    assert all(character.enabled for character in config.characters)


def test_template_loads_with_its_placeholders_filled(tmp_path):
    """Checks that the template stays valid once an operator fills in a real story.

    If it fails: a placeholder hides a value that cannot be changed in the forms.
    """
    folder = _copy(tmp_path)
    save_project(
        folder / "project.yaml",
        {
            "story": {"id": "gift-of-the-magi", "title": "The Gift of the Magi"},
            "source": {"document_path": "./TheGiftOfTheMagi.txt", "start_marker": "ONE DOLLAR"},
            "characters": [{"id": "della", "name": "Della",
                            "handle_env": "BLUESKY_HANDLE_FOR_TES_A",
                            "app_password_env": "BLUESKY_APP_PASSWORD_FOR_TES_A"}],
            "content": {"language": "en"},
            "publishing": {"origin": "2026-12-24T08:00:00Z", "dry_run": False},
        },
    )
    config = load_project(resolve_project_paths(folder))
    assert config.story.id == "gift-of-the-magi" and config.characters[0].id == "della"


def test_every_field_has_a_help_comment():
    """Checks the help-text rule of design §18.10: every key of the template has comment lines
    directly above it (the Project Manager shows them as the field's help), and every field of
    ProjectConfig is in the template.

    If it fails: a field was added without its help text, or the template lost a field.
    """
    lines = TEMPLATE.read_text(encoding="utf-8").splitlines()
    keys = set()
    for index, line in enumerate(lines):
        match = KEY.match(line)
        if match is None:
            continue
        keys.add(match["key"])
        if match["key"] in DOCUMENTED_BY_PARENT:
            continue
        above = lines[index - 1].strip() if index else ""
        assert above.startswith("#"), f"no help comment above '{match['key']}' (line {index + 1})"
    assert set(ProjectConfig.model_fields) <= keys
