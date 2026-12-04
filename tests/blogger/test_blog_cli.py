import pytest

from microblogger.blogger.cli import build_parser, main
from microblogger.blogger.ledger import LedgerFile
from microblogger.common.files import load_yaml
from microblogger.common.models import Chronicle, Ledger
from microblogger.generator.pipeline import run_generator

ORIGIN_PAST = "2020-01-01T00:00:00Z"


@pytest.fixture(autouse=True)
def no_real_dotenv(monkeypatch):
    """Keep the operator's real .env out of the tests."""
    monkeypatch.setattr("microblogger.blogger.cli.load_dotenv_file", lambda *a, **k: False)


def _set_project(project_dir, *, dry_run: bool, origin: str | None = None) -> None:
    path = project_dir / "project.yaml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("dry_run: true", f"dry_run: {'true' if dry_run else 'false'}")
    if origin is not None:
        text = text.replace('origin: "2026-12-10T08:00:00Z"', f'origin: "{origin}"')
    path.write_text(text, encoding="utf-8")


def _log(project_dir) -> str:
    return (project_dir / "blogger.log").read_text(encoding="utf-8")


def test_help_lists_every_option(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])

    out = capsys.readouterr().out
    assert excinfo.value.code == 0
    for option in ("--dry-run", "--testconn", "--reset-ledger", "--yes", "--verbose"):
        assert option in out


def test_reset_without_yes_exits_two_and_leaves_the_ledger_unchanged(project_dir):
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--reset-ledger"])

    assert excinfo.value.code == 2
    assert ledger_path.read_bytes() == before


def test_yes_without_reset_is_a_usage_error(project_dir):
    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--yes"])

    assert excinfo.value.code == 2


def test_dry_run_with_reset_is_refused(project_dir):
    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--dry-run", "--reset-ledger", "--yes"])

    assert excinfo.value.code == 2


HANDLE_VAR = "BLUESKY_HANDLE_FOR_TES_A"
PASSWORD_VAR = "BLUESKY_APP_PASSWORD_FOR_TES_A"


@pytest.fixture
def no_credentials(monkeypatch):
    monkeypatch.delenv(HANDLE_VAR, raising=False)
    monkeypatch.delenv(PASSWORD_VAR, raising=False)


def test_testconn_without_credentials_names_the_variables_and_exits_one(project_dir, no_credentials):
    code = main([str(project_dir), "--testconn"])

    assert code == 1
    log = _log(project_dir)
    assert HANDLE_VAR in log and PASSWORD_VAR in log


def test_testconn_needs_no_chronicle(project_dir, make_publisher):
    (project_dir / "chronicle.yaml").unlink()

    code = main([str(project_dir), "--testconn"], publisher=make_publisher())

    assert code == 0


def test_testconn_reports_each_detail_line_and_passes(project_dir, make_publisher):
    from microblogger.publishing.base import HealthResult

    publisher = make_publisher(health=HealthResult(ok=True, details=["service: https://bsky.social"]))

    code = main([str(project_dir), "--testconn"], publisher=publisher)

    assert code == 0
    log = _log(project_dir)
    assert "service: https://bsky.social" in log
    assert "connection check passed" in log


def test_testconn_failure_exits_one(project_dir, make_publisher):
    from microblogger.publishing.base import HealthResult

    publisher = make_publisher(health=HealthResult(ok=False, details=["status: failed (auth)"]))

    code = main([str(project_dir), "--testconn"], publisher=publisher)

    assert code == 1
    assert "connection check failed" in _log(project_dir)


def test_testconn_never_prints_the_password(project_dir, make_publisher, monkeypatch, capsys):
    from microblogger.publishing.base import HealthResult

    secret = "abcd-efgh-ijkl-mnop"
    monkeypatch.setenv(PASSWORD_VAR, secret)
    leaky = HealthResult(ok=True, details=[f"debug echo {secret}"])

    main([str(project_dir), "--testconn", "-v"], publisher=make_publisher(health=leaky))

    assert secret not in _log(project_dir)
    assert secret not in capsys.readouterr().out


def test_sample_project_defaults_to_dry_run_and_writes_no_ledger_changes(project_dir):
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    code = main([str(project_dir)])

    assert code == 0
    log = _log(project_dir)
    for entry_id in ("e-0001", "e-0002", "e-0003"):
        assert f"DRY RUN would publish {entry_id}" in log
    assert ledger_path.read_bytes() == before


def test_dry_run_does_not_create_a_missing_ledger(project_dir):
    (project_dir / "publication-ledger.yaml").unlink()

    assert main([str(project_dir), "--dry-run"]) == 0

    assert not (project_dir / "publication-ledger.yaml").exists()


def test_dry_run_does_not_need_an_origin(project_dir):
    _set_project(project_dir, dry_run=True, origin="")

    assert main([str(project_dir), "--dry-run"]) == 0


def test_publish_run_needs_an_origin(project_dir, make_publisher):
    _set_project(project_dir, dry_run=False, origin="")

    code = main([str(project_dir)], publisher=make_publisher())

    assert code == 1
    assert "publishing.origin is required" in _log(project_dir)


def test_publish_run_without_credentials_stops_before_touching_the_ledger(project_dir, no_credentials):
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    (project_dir / "publication-ledger.yaml").unlink()

    code = main([str(project_dir)])

    assert code == 1
    log = _log(project_dir)
    assert HANDLE_VAR in log and PASSWORD_VAR in log
    assert not (project_dir / "publication-ledger.yaml").exists()


def test_publish_run_with_a_publisher_posts_only_what_is_due(project_dir, make_publisher):
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    publisher = make_publisher()

    code = main([str(project_dir)], publisher=publisher)

    assert code == 0
    assert len(publisher.published) == 1
    ledger = load_yaml(project_dir / "publication-ledger.yaml", Ledger)
    assert ledger.entries["e-0001"].status == "published"
    assert "e-0002" not in ledger.entries


@pytest.mark.parametrize("flags, expect_debug", [([], False), (["-v"], True)], ids=["quiet", "verbose"])
def test_verbose_flag_controls_debug_lines(project_dir, make_publisher, flags, expect_debug):
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)

    main([str(project_dir), *flags], publisher=make_publisher())

    assert ("entry e-0001: due" in _log(project_dir)) is expect_debug


def test_reset_restores_the_ledger_and_leaves_the_chronicle_unchanged(project_dir, make_publisher):
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    main([str(project_dir)], publisher=make_publisher())
    chronicle_path = project_dir / "chronicle.yaml"
    chronicle_before = chronicle_path.read_bytes()

    code = main([str(project_dir), "--reset-ledger", "--yes"])

    assert code == 0
    assert chronicle_path.read_bytes() == chronicle_before
    ledger = LedgerFile.load(project_dir / "publication-ledger.yaml", "gift-of-the-magi-della")
    assert ledger.get("e-0001").status == "unpublished"
    assert ledger.time_adjustment.total_seconds() == 0


def test_story_mismatch_stops_the_run(project_dir):
    ledger_path = project_dir / "publication-ledger.yaml"
    ledger_path.write_text(
        ledger_path.read_text(encoding="utf-8").replace("gift-of-the-magi-della", "other-story"),
        encoding="utf-8",
    )

    code = main([str(project_dir), "--dry-run"])

    assert code == 1
    assert "belongs to story 'other-story'" in _log(project_dir)


def test_missing_chronicle_is_reported(project_dir):
    (project_dir / "chronicle.yaml").unlink()

    code = main([str(project_dir), "--dry-run"])

    assert code == 1
    assert "required file not found" in _log(project_dir)


def test_chronicle_from_the_phase_2_pipeline_is_accepted_by_dry_run(project_dir, make_runner):
    """Cross-check between phases: the generator's output is valid input for the Blogger."""
    run_generator(project_dir, make_runner())
    chronicle = load_yaml(project_dir / "chronicle.yaml", Chronicle)

    code = main([str(project_dir), "--dry-run"])

    assert code == 0
    log = _log(project_dir)
    for entry in chronicle.entries:
        assert f"DRY RUN would publish {entry.entry_id}" in log


def test_parser_names_the_program():
    assert build_parser().prog == "mb-blog"
