"""Secrets check (acceptance 9, work-plan Phase 4 step 4).

Scans the files that go into git for credential values, and checks that the project files hold
only variable names. Test code is not scanned: it contains fake secrets on purpose.
The real .env and secrets.md are git-ignored and are never read here.
"""

import re
from pathlib import Path

import yaml

from microblogger.common.models import ENV_NAME

REPO_ROOT = Path(__file__).resolve().parents[1]

# Files that are committed and may contain text an operator could paste a secret into.
SCANNED_FILES = [
    ".env.example",
    "README.md",
    "bluesky_how.md",
    "requirements.md",
    "design.md",
    "work-plan.md",
]
SCANNED_GLOBS = ["tests/fixtures/**/*"]  # test_data is not read by the tests (see tests/readme.md)

APP_PASSWORD_SHAPE = re.compile(r"\b[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}\b")
API_KEY_SHAPE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")


def _is_placeholder(value: str) -> bool:
    """xxxx-xxxx-xxxx-xxxx and similar examples are allowed."""
    return set(value.replace("-", "")) <= {"x"}


def _scanned_paths() -> list[Path]:
    paths = [REPO_ROOT / name for name in SCANNED_FILES if (REPO_ROOT / name).is_file()]
    for pattern in SCANNED_GLOBS:
        paths += [p for p in REPO_ROOT.glob(pattern) if p.is_file() and p.suffix != ".log"]
    return paths


def test_committed_files_hold_no_credential_values():
    findings = []
    for path in _scanned_paths():
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in APP_PASSWORD_SHAPE.finditer(text):
            if not _is_placeholder(match.group()):
                findings.append(f"{path.relative_to(REPO_ROOT)}: app-password-shaped value")
        for match in API_KEY_SHAPE.finditer(text):
            findings.append(f"{path.relative_to(REPO_ROOT)}: API-key-shaped value")

    assert findings == []


def test_project_files_hold_variable_names_not_values():
    project_files = list(REPO_ROOT.glob("tests/fixtures/**/project.yaml"))
    assert project_files, "expected at least one fixture project.yaml"

    for path in project_files:
        account = yaml.safe_load(path.read_text(encoding="utf-8"))["account"]
        for key in ("handle_env", "app_password_env"):
            value = account[key]
            assert ENV_NAME.match(value), f"{path.name}: {key} must be a variable name"


def test_gitignore_covers_env_files_and_logs():
    lines = {line.strip() for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()}

    assert ".env" in lines
    assert "*.log" in lines
    assert "secrets.md" in lines or "secrets.*" in lines
