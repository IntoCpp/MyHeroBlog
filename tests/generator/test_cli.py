import pytest

from microblogger.common.errors import GenerationError
from microblogger.generator.cli import build_parser, main

SECRET = "s3cr3t-value-123"


@pytest.fixture(autouse=True)
def no_real_dotenv(monkeypatch):
    """Keep the operator's real .env out of the tests, and make sure no test can reach OpenAI."""
    monkeypatch.setattr("microblogger.generator.cli.load_dotenv_file", lambda *a, **k: False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


def _log(project_dir) -> str:
    return (project_dir / "generator.log").read_text(encoding="utf-8")


def test_successful_run_returns_zero_and_writes_chronicle(project_dir, make_runner, capsys):
    runner = make_runner()

    code = main([str(project_dir)], runner=runner)

    assert code == 0
    assert (project_dir / "chronicle.yaml").is_file()
    assert "chronicle written: 3 entries" in _log(project_dir)
    assert "chronicle written" in capsys.readouterr().out


def test_missing_project_folder_is_an_error(tmp_path, capsys):
    code = main([str(tmp_path / "no-such-folder")])

    assert code == 1
    assert "project folder not found" in capsys.readouterr().err


def test_missing_request_file_is_logged_and_returns_one(tmp_path, capsys):
    folder = tmp_path / "empty-project"
    folder.mkdir()

    code = main([str(folder)])

    assert code == 1
    assert "required file not found" in _log(folder)


def test_no_arguments_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main([])

    assert excinfo.value.code == 2


def test_without_cache_and_without_api_key_the_run_stops_with_a_clear_message(project_dir):
    code = main([str(project_dir)])

    assert code == 1
    log = _log(project_dir)
    assert "needs an AI call" in log
    assert "OPENAI_API_KEY is not set" in log


def test_cached_stages_run_without_ai(project_dir, make_runner):
    assert main([str(project_dir)], runner=make_runner()) == 0

    code = main([str(project_dir)])

    assert code == 0
    assert "cache hit" in _log(project_dir)


def test_log_has_a_run_header_and_a_start_line_for_each_stage(project_dir, make_runner):
    main([str(project_dir)], runner=make_runner())

    log = _log(project_dir)
    assert "mb-generate started: generate chronicle" in log
    for number, name in enumerate(["chapter_analysis", "story_planning", "blog_generation"], start=1):
        assert f"--- stage {number} of 3: {name} started ---" in log


def test_verbose_flag_adds_debug_details(project_dir, make_runner):
    main([str(project_dir), "-v"], runner=make_runner())

    assert "prompt chapter_analysis.md" in _log(project_dir)


def test_debug_details_are_hidden_without_verbose(project_dir, make_runner):
    main([str(project_dir)], runner=make_runner())

    assert "prompt chapter_analysis.md" not in _log(project_dir)


def test_unexpected_error_is_logged_with_traceback_and_returns_one(project_dir, capsys):
    class BrokenRunner:
        def run_stage(self, spec, user_input, model):
            raise RuntimeError("boom")

    code = main([str(project_dir)], runner=BrokenRunner())

    assert code == 1
    log = _log(project_dir)
    assert "unexpected error in the Story Generator" in log
    assert "RuntimeError: boom" in log


def test_secret_values_are_masked_in_console_and_log(project_dir, monkeypatch, capsys):
    monkeypatch.setenv("BLUESKY_APP_PASSWORD_TEST", SECRET)

    class LeakyRunner:
        def run_stage(self, spec, user_input, model):
            raise GenerationError(f"the provider echoed {SECRET}")

    code = main([str(project_dir)], runner=LeakyRunner())

    assert code == 1
    assert SECRET not in _log(project_dir)
    assert SECRET not in capsys.readouterr().out
    assert "***" in _log(project_dir)


def test_short_environment_values_are_not_used_for_masking(project_dir, monkeypatch, make_runner):
    monkeypatch.setenv("SOME_TOKEN", "abc")

    main([str(project_dir)], runner=make_runner())

    assert "chronicle written" in _log(project_dir)
    assert "***" not in _log(project_dir)


def test_help_shows_usage_and_exits_zero(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])

    out = capsys.readouterr().out
    assert excinfo.value.code == 0
    assert "mb-generate" in out
    assert "--verbose" in out


def test_parser_names_the_program():
    assert build_parser().prog == "mb-generate"
