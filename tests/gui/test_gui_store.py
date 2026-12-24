from pathlib import Path

import pytest

from microblogger.gui.store import AppState, load_state, save_state


def test_new_state_when_file_missing(tmp_path: Path) -> None:
    """A missing state file gives a new empty state.

    Expected: No project, interval 10.
    If it fails: store.load_state.
    """
    state = load_state(tmp_path / "projects.yaml")
    assert state.projects == [] and state.settings.default_interval_minutes == 10


def test_add_save_load_roundtrip(tmp_path: Path, project_dir: Path) -> None:
    """The state survives a save and load.

    Expected: Path, interval, running flag and positions kept.
    If it fails: store.AppState / save_state.
    """
    state = AppState()
    state.settings.default_interval_minutes = 7
    entry = state.add(project_dir, "Gift")
    entry.running = True
    entry.acknowledged = {"blogger.log": 120}
    path = tmp_path / "state" / "projects.yaml"
    save_state(state, path)
    loaded = load_state(path)
    assert loaded.projects[0].path == str(project_dir.resolve())
    assert loaded.projects[0].interval_minutes == 7
    assert loaded.projects[0].running and loaded.projects[0].acknowledged == {"blogger.log": 120}


def test_duplicate_folder_refused(project_dir: Path) -> None:
    """A folder already listed is refused, also by another spelling.

    Expected: ValueError 'already'.
    If it fails: store.AppState.add.
    """
    state = AppState()
    state.add(project_dir, "Gift")
    with pytest.raises(ValueError, match="already"):
        state.add(project_dir / ".." / project_dir.name, "Again")


def test_remove_refused_while_running_and_never_deletes(project_dir: Path) -> None:
    """Remove is refused while running and never deletes files (GUI-5).

    Expected: Refused, then removed; project.yaml still there.
    If it fails: store.AppState.remove.
    """
    state = AppState()
    entry = state.add(project_dir, "Gift")
    entry.running = True
    with pytest.raises(ValueError, match="Stop the project first"):
        state.remove(project_dir)
    entry.running = False
    state.remove(project_dir)
    assert state.projects == [] and (project_dir / "project.yaml").is_file()
