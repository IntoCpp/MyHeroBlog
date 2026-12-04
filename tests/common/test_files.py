from datetime import timedelta

import pytest

import microblogger.common.files as files_module
from microblogger.common.errors import FileMissingError, ValidationError
from microblogger.common.files import load_yaml, resolve_project_paths, save_yaml_atomic
from microblogger.common.models import Ledger, ProjectConfig


def test_missing_file_names_the_path(tmp_path):
    missing = tmp_path / "project.yaml"
    with pytest.raises(FileMissingError, match="project.yaml"):
        load_yaml(missing, ProjectConfig)


def test_invalid_yaml_is_a_validation_error(tmp_path):
    path = tmp_path / "project.yaml"
    path.write_text("platform: [unclosed", encoding="utf-8")
    with pytest.raises(ValidationError, match="invalid YAML"):
        load_yaml(path, ProjectConfig)


def test_invalid_field_is_named_in_the_message(tmp_path):
    path = tmp_path / "project.yaml"
    path.write_text(
        "schema_version: 1\n"
        "platform: bluesky\n"
        "account:\n"
        "  handle_env: BLUESKY_HANDLE\n"
        "  app_password_env: BLUESKY_APP_PASSWORD\n"
        "publishing:\n"
        "  origin: not-a-date\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError) as info:
        load_yaml(path, ProjectConfig)
    assert "project.yaml" in str(info.value)
    assert "publishing.origin" in str(info.value)


def test_empty_file_reports_missing_fields_instead_of_crashing(tmp_path):
    path = tmp_path / "project.yaml"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValidationError, match="platform"):
        load_yaml(path, ProjectConfig)


def test_save_then_load_round_trips_durations(tmp_path):
    path = tmp_path / "publication-ledger.yaml"
    ledger = Ledger.model_validate(
        {"schema_version": 1, "story_id": "s", "time_adjustment": "12s"}
    )
    save_yaml_atomic(path, ledger)

    text = path.read_text(encoding="utf-8")
    assert 'time_adjustment: 12s' in text

    loaded = load_yaml(path, Ledger)
    assert loaded.time_adjustment == timedelta(seconds=12)


def test_failed_write_keeps_the_old_file_and_leaves_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "publication-ledger.yaml"
    original = Ledger.model_validate({"schema_version": 1, "story_id": "original"})
    save_yaml_atomic(path, original)
    before = path.read_text(encoding="utf-8")

    def broken_replace(source, target):
        raise OSError("simulated failure while replacing the file")

    monkeypatch.setattr(files_module.os, "replace", broken_replace)
    changed = Ledger.model_validate({"schema_version": 1, "story_id": "changed"})
    with pytest.raises(OSError):
        save_yaml_atomic(path, changed)

    assert path.read_text(encoding="utf-8") == before
    assert not (tmp_path / "publication-ledger.yaml.tmp").exists()


def test_resolve_project_paths_uses_standard_names(tmp_path):
    paths = resolve_project_paths(tmp_path)
    assert paths.chronicle == tmp_path / "chronicle.yaml"
    assert paths.ledger == tmp_path / "publication-ledger.yaml"
    assert paths.cache_story_planning == tmp_path / "cache-story-planning.yaml"
    assert paths.blogger_log == tmp_path / "blogger.log"


def test_resolve_project_paths_requires_the_folder(tmp_path):
    with pytest.raises(FileMissingError, match="project folder not found"):
        resolve_project_paths(tmp_path / "does-not-exist")
