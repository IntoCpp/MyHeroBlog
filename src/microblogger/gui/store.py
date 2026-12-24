"""The app's saved state: settings and the project list of ongoing_blog/projects.yaml
(requirements GUI-3, GUI-7; design §17.5). No secret is stored here."""

from datetime import datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import AwareDatetime, BaseModel, Field

from microblogger.common.files import load_yaml, write_text_atomic

STATE_DIR = Path("ongoing_blog")
STATE_FILE = STATE_DIR / "projects.yaml"
DEFAULT_INTERVAL = 10  # minutes


class Settings(BaseModel):
    default_interval_minutes: int = Field(default=DEFAULT_INTERVAL, ge=1)
    show_utc: bool = False


class TestConnection(BaseModel):
    __test__ = False  # not a pytest class
    at: AwareDatetime
    ok: bool
    summary: str = ""


class ProjectEntry(BaseModel):
    name: str
    path: str
    running: bool = False
    interval_minutes: int = Field(default=DEFAULT_INTERVAL, ge=1)
    # Byte offset per log file name up to which WARNING/ERROR lines are acknowledged (GUI-28).
    acknowledged: dict[str, int] = Field(default_factory=dict)
    last_testconn: TestConnection | None = None


class AppState(BaseModel):
    schema_version: Literal[1] = 1
    settings: Settings = Field(default_factory=Settings)
    projects: list[ProjectEntry] = Field(default_factory=list)

    def find(self, path: str | Path) -> ProjectEntry | None:
        key = _key(path)
        return next((p for p in self.projects if _key(p.path) == key), None)

    def add(self, path: str | Path, name: str) -> ProjectEntry:
        """Add a folder; refuses one already listed (GUI-4)."""
        folder = Path(path).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError(f"not a folder: {folder}")
        if self.find(folder) is not None:
            raise ValueError(f"already in the list: {folder}")
        entry = ProjectEntry(
            name=name, path=str(folder), interval_minutes=self.settings.default_interval_minutes
        )
        self.projects.append(entry)
        return entry

    def remove(self, path: str | Path) -> None:
        """Take a project off the list; never deletes files; refused while running (GUI-5)."""
        entry = self.find(path)
        if entry is None:
            return
        if entry.running:
            raise ValueError("Stop the project first")
        self.projects.remove(entry)


def _key(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve())


def load_state(path: Path = STATE_FILE) -> AppState:
    """The saved state, or a new one when the file does not exist."""
    return load_yaml(path, AppState) if Path(path).is_file() else AppState()


def save_state(state: AppState, path: Path = STATE_FILE) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    data = state.model_dump(mode="json")
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    write_text_atomic(Path(path), text)


def testconn_result(at: datetime, ok: bool, summary: str) -> TestConnection:
    return TestConnection(at=at, ok=ok, summary=summary)
