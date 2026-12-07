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
    """Checks the basic success path of mb-generate.

    Expected: exit code 0, chronicle.yaml written, "chronicle written: 3 entries" in the log and
    on the console.
    If it fails: main() does not return 0 after a successful pipeline, or the log line changed.
    """
    runner = make_runner()

    code = main([str(project_dir)], runner=runner)

    assert code == 0
    assert (project_dir / "chronicle.yaml").is_file()
    assert "chronicle written: 3 entries" in _log(project_dir)
    assert "chronicle written" in capsys.readouterr().out


def test_missing_project_folder_is_an_error(tmp_path, capsys):
    """Checks that a project folder that does not exist is reported on the console (stderr),
    since there is no log file to write to yet.

    Expected: exit code 1 and "project folder not found" on stderr.
    If it fails: the error is not printed before setup_logging() needs the folder.
    """
    code = main([str(tmp_path / "no-such-folder")])

    assert code == 1
    assert "project folder not found" in capsys.readouterr().err


def test_missing_request_file_is_logged_and_returns_one(tmp_path, capsys):
    """Checks that a folder without generation-request.yaml is reported in generator.log.

    Expected: exit code 1 and "required file not found" in the log.
    If it fails: the missing-file error is not logged, so the operator has no record of it.
    """
    folder = tmp_path / "empty-project"
    folder.mkdir()

    code = main([str(folder)])

    assert code == 1
    assert "required file not found" in _log(folder)


def test_no_arguments_is_a_usage_error(capsys):
    """Checks that running mb-generate with no project folder is an argument error.

    Expected: SystemExit with code 2 (argparse's usage error).
    If it fails: the project folder argument is made optional, or the exit code changed.
    """
    with pytest.raises(SystemExit) as excinfo:
        main([])

    assert excinfo.value.code == 2


def test_without_cache_and_without_api_key_the_run_stops_with_a_clear_message(project_dir):
    """Checks the first-run case: no caches and no API key. The run must stop before any AI call
    and say what to do.

    Expected: exit code 1, the log names the stage that needs AI and the missing OPENAI_API_KEY.
    If it fails: the run goes ahead without a key, or the message does not help the operator.
    """
    code = main([str(project_dir)])

    assert code == 1
    log = _log(project_dir)
    assert "needs an AI call" in log
    assert "OPENAI_API_KEY is not set" in log


def test_cached_stages_run_without_ai(project_dir, make_runner):
    """Checks that after one successful run, a second run uses the caches and needs no AI key.

    Expected: exit code 0 and "cache hit" in the log.
    If it fails: the second run tries to call the AI even though the caches exist.
    """
    assert main([str(project_dir)], runner=make_runner()) == 0

    code = main([str(project_dir)])

    assert code == 0
    assert "cache hit" in _log(project_dir)


def test_log_has_a_run_header_and_a_start_line_for_each_stage(project_dir, make_runner):
    """Checks the log layout that helps the operator find each run and each stage.

    Expected: the run header "mb-generate started" is present, and a "--- stage N of 3: <name>
    started ---" line for each stage.
    If it fails: log_run_start() or the stage markers in the pipeline changed, which breaks
    the operator's way of reading generator.log.
    """
    main([str(project_dir)], runner=make_runner())

    log = _log(project_dir)
    assert "mb-generate started: generate chronicle" in log
    for number, name in enumerate(["chapter_analysis", "story_planning", "blog_generation"], start=1):
        assert f"--- stage {number} of 3: {name} started ---" in log


def test_verbose_flag_adds_debug_details(project_dir, make_runner):
    """Checks that -v adds the prompt-file debug line to generator.log.

    Expected: "prompt chapter_analysis.md" is in the log.
    If it fails: the -v flag is not reaching the logger, or the debug line was removed.
    """
    main([str(project_dir), "-v"], runner=make_runner())

    assert "prompt chapter_analysis.md" in _log(project_dir)


def test_debug_details_are_hidden_without_verbose(project_dir, make_runner):
    """Checks the other side of the -v rule: without -v, the debug line is not written.

    Expected: "prompt chapter_analysis.md" is absent from the log.
    If it fails: debug output appears on every run, which clutters the log.
    """
    main([str(project_dir)], runner=make_runner())

    assert "prompt chapter_analysis.md" not in _log(project_dir)


def test_unexpected_error_is_logged_with_traceback_and_returns_one(project_dir, capsys):
    """Checks the safety net: an error that is not one of ours (here RuntimeError) is still
    logged with its traceback and returns exit code 1 instead of crashing.

    Expected: exit 1, the log says "unexpected error in the Story Generator" and "RuntimeError: boom".
    If it fails: an unexpected exception escapes main() and the operator sees no log record.
    """
    class BrokenRunner:
        def run_stage(self, spec, user_input, model):
            raise RuntimeError("boom")

    code = main([str(project_dir)], runner=BrokenRunner())

    assert code == 1
    log = _log(project_dir)
    assert "unexpected error in the Story Generator" in log
    assert "RuntimeError: boom" in log


def test_secret_values_are_masked_in_console_and_log(project_dir, monkeypatch, capsys):
    """Checks that a secret from the environment that shows up in an error message is masked in
    both the console and the log (BL-26).

    Setup: an error message contains the value of a secret-like variable.
    Expected: the secret is absent from the log and the console, and "***" is in the log.
    If it fails: the secret values are not passed to setup_logging(), or masking was skipped.
    """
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
    """Checks that a short secret-like value (3 characters) is not used for masking, so ordinary
    text in the logs is not replaced by "***".

    Expected: the log has the success line and no "***".
    If it fails: the minimum length for masking in env.py was lowered, or removed.
    """
    monkeypatch.setenv("SOME_TOKEN", "abc")

    main([str(project_dir)], runner=make_runner())

    assert "chronicle written" in _log(project_dir)
    assert "***" not in _log(project_dir)


def test_help_shows_usage_and_exits_zero(capsys):
    """Checks that mb-generate --help shows its name and the -v option, and exits 0.

    Expected: "mb-generate" and "--verbose" appear in the help text.
    If it fails: the parser was renamed or the option removed.
    """
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])

    out = capsys.readouterr().out
    assert excinfo.value.code == 0
    assert "mb-generate" in out
    assert "--verbose" in out


def test_parser_names_the_program():
    """Checks that the generator's argument parser identifies itself as mb-generate.

    Expected: prog is "mb-generate".
    If it fails: build_parser() was given a different prog name.
    """
    assert build_parser().prog == "mb-generate"
