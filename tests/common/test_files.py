from datetime import timedelta

import pytest

import microblogger.common.files as files_module
from microblogger.common.errors import FileMissingError, ValidationError
from microblogger.common.files import load_yaml, resolve_project_paths, save_yaml_atomic
from microblogger.common.models import Ledger, ProjectConfig


def test_missing_file_names_the_path(tmp_path):
    """Checks that loading an absent YAML file gives an error that names the file (ERR-2).

    Expected: FileMissingError mentioning project.yaml.
    If it fails: load_yaml() no longer checks for the file, or the message lost the path.
    """
    missing = tmp_path / "project.yaml"
    with pytest.raises(FileMissingError, match="project.yaml"):
        load_yaml(missing, ProjectConfig)


def test_invalid_yaml_is_a_validation_error(tmp_path):
    """Checks that a file that is not valid YAML is reported as a ValidationError (ERR-1).

    Expected: a ValidationError saying "invalid YAML".
    If it fails: the YAML parse error is not wrapped, so the operator gets a raw traceback.
    """
    path = tmp_path / "project.yaml"
    path.write_text("platform: [unclosed", encoding="utf-8")
    with pytest.raises(ValidationError, match="invalid YAML"):
        load_yaml(path, ProjectConfig)


def test_invalid_field_is_named_in_the_message(tmp_path):
    """Checks that a bad field value's error message names the file and the field.

    Setup: publishing.origin is "not-a-date". Expected: the message contains "project.yaml" and
    "publishing.origin", so the operator knows where to look.
    If it fails: _describe() in files.py lost the file or field name.
    """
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
    """Checks that an empty YAML file gives a validation message, not a crash (None data).

    Expected: a ValidationError that names the missing field "characters".
    If it fails: load_yaml() passes None to Pydantic, or the empty-file case is not handled.
    """
    path = tmp_path / "project.yaml"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValidationError, match="characters"):
        load_yaml(path, ProjectConfig)


def test_save_then_load_round_trips_durations(tmp_path):
    """Checks that a duration is written as "12s" (not an ISO form) and read back the same.

    Expected: the file contains "time_adjustment: 12s", and loading gives 12 seconds.
    If it fails: the duration serializer in models.py changed, which would change the file format.
    """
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
    """Checks that a failed save never leaves a half-written file (ERR-3, ERR-5).

    Setup: os.replace is made to fail after the temporary file is written.
    Expected: the original file is unchanged and no ".tmp" file is left behind.
    If it fails: save_yaml_atomic() cleanup is wrong, or the write no longer goes through a
    temporary file.
    """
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
    """Checks that the standard file names (chronicle.yaml, the ledger, the caches, the logs)
    are the ones in requirements section 4.

    Expected: each path is the expected name inside the project folder.
    If it fails: a file name in resolve_project_paths() was changed. Operators' files would be
    ignored or overwritten under a new name.
    """
    paths = resolve_project_paths(tmp_path)
    assert paths.chronicle == tmp_path / "chronicle.yaml"
    assert paths.ledger == tmp_path / "publication-ledger.yaml"
    assert paths.progress == tmp_path / "generation-progress.yaml"
    assert paths.usage == tmp_path / "generation-usage.yaml"
    assert paths.blogger_log == tmp_path / "blogger.log"


def test_resolve_project_paths_requires_the_folder(tmp_path):
    """Checks that a missing project folder is reported before any file is touched (ERR-2).

    Expected: FileMissingError saying "project folder not found".
    If it fails: resolve_project_paths() no longer checks that the folder exists.
    """
    with pytest.raises(FileMissingError, match="project folder not found"):
        resolve_project_paths(tmp_path / "does-not-exist")
