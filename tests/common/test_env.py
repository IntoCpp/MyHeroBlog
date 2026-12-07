import os

import pytest

from microblogger.common.env import load_dotenv_file, secret_values


@pytest.fixture
def isolated_environ(monkeypatch):
    """Give each test its own copy of os.environ, so values loaded from .env do not leak."""
    monkeypatch.setattr(os, "environ", os.environ.copy())


def test_values_from_the_env_file_are_loaded(tmp_path, isolated_environ):
    """Checks that variables in a .env file are loaded into the environment (design 10).

    Expected: load_dotenv_file() returns True and the variable is set.
    If it fails: the .env file is not read, or the path is wrong.
    """
    env_file = tmp_path / ".env"
    env_file.write_text("MB_TEST_FROM_FILE=loaded-value\n", encoding="utf-8")

    assert load_dotenv_file(env_file) is True
    assert os.environ["MB_TEST_FROM_FILE"] == "loaded-value"


def test_variables_already_in_the_environment_win(tmp_path, isolated_environ, monkeypatch):
    """Checks that a variable set in the shell (or Windows settings) is not overwritten by .env.

    Expected: the shell value "from-shell" is kept.
    If it fails: load_dotenv_file() is loading with override=True.
    """
    monkeypatch.setenv("MB_TEST_PRESET", "from-shell")
    env_file = tmp_path / ".env"
    env_file.write_text("MB_TEST_PRESET=from-file\n", encoding="utf-8")

    load_dotenv_file(env_file)
    assert os.environ["MB_TEST_PRESET"] == "from-shell"


def test_a_missing_env_file_is_not_an_error(tmp_path, isolated_environ):
    """Checks that the tools run without a .env file (it is optional).

    Expected: load_dotenv_file() returns False and raises nothing.
    If it fails: a missing .env is now treated as an error.
    """
    assert load_dotenv_file(tmp_path / "absent.env") is False


def test_secret_values_picks_secret_like_names_only(isolated_environ, monkeypatch):
    """Checks which environment values are used for log masking (BL-26).

    Expected: values of names containing PASSWORD, API_KEY, TOKEN or SECRET are included when
    they are at least 6 characters. Other names (such as a handle) and short values are left out.
    If it fails: the name list in env.py changed, or the length limit changed. A leaked secret
    would reach the logs, or ordinary text would be masked.
    """
    for name in list(os.environ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MB_TEST_APP_PASSWORD", "abcd-efgh-ijkl-mnop")
    monkeypatch.setenv("MB_TEST_API_KEY", "sk-test-key-value")
    monkeypatch.setenv("MB_TEST_HANDLE", "some-handle-name")
    monkeypatch.setenv("MB_TEST_SHORT_TOKEN", "abc")

    values = secret_values()

    assert "abcd-efgh-ijkl-mnop" in values
    assert "sk-test-key-value" in values
    assert "some-handle-name" not in values
    assert "abc" not in values  # too short to mask safely
