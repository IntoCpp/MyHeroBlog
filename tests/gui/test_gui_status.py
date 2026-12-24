from datetime import UTC, datetime, timedelta
from pathlib import Path

from gui_data import ENV, NOW, live_project  # noqa: F401 - fixture

from microblogger.blogger.ledger import LedgerFile
from microblogger.common.project_writer import save_project
from microblogger.gui import status


def _status(folder: Path, **kwargs) -> status.ProjectStatus:
    kwargs.setdefault("env", ENV)
    return status.project_status(folder, NOW, tz=UTC, **kwargs)


def test_missing_project_yaml_offers_template(tmp_path: Path) -> None:
    """A folder without project.yaml is Blocked with the template offer (GUI-4).

    Expected: Blocked, offer create.
    If it fails: status.load_snapshot.
    """
    result = _status(tmp_path)
    assert result.state == status.BLOCKED and result.offer == status.OFFER_CREATE


def test_revision3_offers_conversion(tmp_path: Path) -> None:
    """A revision-3 project.yaml is Blocked with the conversion offer.

    Expected: Blocked, offer convert.
    If it fails: status.load_snapshot (OLD_FORMAT_HINT).
    """
    (tmp_path / "project.yaml").write_text("schema_version: 1\n", encoding="utf-8")
    result = _status(tmp_path)
    assert result.state == status.BLOCKED and result.offer == status.OFFER_CONVERT


def test_dry_run(project_dir: Path) -> None:
    """The sample project (dry run) shows Dry run.

    Expected: Dry run.
    If it fails: status.project_status precedence.
    """
    assert _status(project_dir).state == status.DRY_RUN


def test_ready_and_overview_values(live_project: Path) -> None:
    """A live project shows Ready and the overview values.

    Expected: Counts, next entry, missed count, credentials, story end.
    If it fails: status._entries / _credentials.
    """
    result = _status(live_project)
    assert result.state == status.READY
    assert (result.total, result.publishable, result.published) == (3, 3, 0)
    assert result.next.entry_id == "e-0001"
    assert result.next.time == datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
    assert result.missed == 1  # due 08:00, now 09:00, catch_up_after 30m
    assert result.reason == "catching up (1 missed)"
    assert result.credentials == {name: True for name in ENV}
    assert result.story_end == datetime(2026, 12, 11, 8, 0, tzinfo=UTC)


def test_missing_credentials_block_run(live_project: Path) -> None:
    """Missing credentials block Run.

    Expected: Blocked naming the variable.
    If it fails: status._blocked_reason.
    """
    result = _status(live_project, env={})
    assert result.state == status.BLOCKED
    assert "BLUESKY_HANDLE_FOR_TES_A" in result.reason


def test_missing_origin_blocks_run(live_project: Path) -> None:
    """A missing origin blocks Run.

    Expected: Blocked mentioning the origin.
    If it fails: status._blocked_reason.
    """
    save_project(live_project / "project.yaml", {"publishing": {"origin": None}})
    result = _status(live_project)
    assert result.state == status.BLOCKED and "origin" in result.reason


def test_source_missing(live_project: Path) -> None:
    """A missing source file is Blocked.

    Expected: The reason names the source.
    If it fails: status._blocked_reason.
    """
    (live_project / "TheGiftOfTheMagi.txt").unlink()
    assert "source file not found" in _status(live_project).reason


def test_running_and_warnings(live_project: Path) -> None:
    """Running shows the next post time; new warnings turn it yellow.

    Expected: Running with the time; then Running with new warnings.
    If it fails: status.project_status, _running_reason.
    """
    ledger = LedgerFile.load(live_project / "publication-ledger.yaml", "gift-of-the-magi-della")
    ledger.mark_published("e-0001", "bluesky", "uri", NOW - timedelta(minutes=50), 1, "cid")
    ledger.save()
    running = _status(live_project, running=True)
    assert running.state == status.RUNNING
    assert running.reason == "next post Thu 10 Dec 20:00"
    assert running.last.entry_id == "e-0001"
    assert _status(live_project, running=True, new_warnings=2).state == status.WARNINGS


def test_permanent_failure_blocks(live_project: Path) -> None:
    """A permanent failure of the next entry is Blocked.

    Expected: Blocked, permanent_failure set.
    If it fails: status._entries / _blocked_reason.
    """
    ledger = LedgerFile.load(live_project / "publication-ledger.yaml", "gift-of-the-magi-della")
    ledger.mark_failed("e-0001", "rejected", permanent=True, attempts=1)
    ledger.save()
    result = _status(live_project, running=True)
    assert result.state == status.BLOCKED and result.permanent_failure
    assert "failed permanently" in result.reason


def test_complete_and_all_published(live_project: Path) -> None:
    """All published: Ready with 'generate the next part', Complete once the story is complete.

    Expected: Ready then Complete with 100%.
    If it fails: status.project_status, _generation.
    """
    ledger = LedgerFile.load(live_project / "publication-ledger.yaml", "gift-of-the-magi-della")
    for entry_id in ("e-0001", "e-0002", "e-0003"):
        ledger.mark_published(entry_id, "bluesky", "uri", NOW, 1, "cid")
    ledger.save()
    ready = _status(live_project)
    assert ready.state == status.READY
    assert ready.reason == "all entries published; generate the next part"
    (live_project / "generation-progress.yaml").write_text(
        "schema_version: 1\nstory_id: gift-of-the-magi-della\nsource_sha256: x\n"
        "source_length: 10\nsource_offset: 10\ncomplete: true\n",
        encoding="utf-8",
    )
    complete = _status(live_project)
    assert complete.state == status.COMPLETE and complete.source_percent == 100


def test_last_block_shown_until_run_clears_it(live_project: Path) -> None:
    """The last blocked step's reason shows as Blocked.

    Expected: Blocked with that reason.
    If it fails: status._blocked_reason (last_block).
    """
    result = _status(live_project, last_block="the run stopped before posting e-0001")
    assert result.state == status.BLOCKED and "stopped" in result.reason


def test_interval_warning(live_project: Path) -> None:
    """An interval longer than catch_up_after is flagged (GUI-9).

    Expected: 45 min flagged, 10 min not.
    If it fails: status.project_status (interval_too_long).
    """
    assert _status(live_project, interval_minutes=45).interval_too_long
    assert not _status(live_project, interval_minutes=10).interval_too_long


def test_read_env_prefers_environment(tmp_path: Path, monkeypatch) -> None:
    """The env display reads .env with the environment winning.

    Expected: Environment value for X, file value for Y.
    If it fails: status.read_env.
    """
    env_file = tmp_path / ".env"
    env_file.write_text("MB_GUI_TEST_X=from-file\nMB_GUI_TEST_Y=file\n", encoding="utf-8")
    monkeypatch.setenv("MB_GUI_TEST_X", "from-env")
    values = status.read_env(env_file)
    assert values["MB_GUI_TEST_X"] == "from-env" and values["MB_GUI_TEST_Y"] == "file"
