import os

import pytest

from microblogger.common.env import load_dotenv_file


@pytest.fixture
def isolated_environ(monkeypatch):
    """Give each test its own copy of os.environ, so values loaded from .env do not leak."""
    monkeypatch.setattr(os, "environ", os.environ.copy())


def test_values_from_the_env_file_are_loaded(tmp_path, isolated_environ):
    env_file = tmp_path / ".env"
    env_file.write_text("MB_TEST_FROM_FILE=loaded-value\n", encoding="utf-8")

    assert load_dotenv_file(env_file) is True
    assert os.environ["MB_TEST_FROM_FILE"] == "loaded-value"


def test_variables_already_in_the_environment_win(tmp_path, isolated_environ, monkeypatch):
    monkeypatch.setenv("MB_TEST_PRESET", "from-shell")
    env_file = tmp_path / ".env"
    env_file.write_text("MB_TEST_PRESET=from-file\n", encoding="utf-8")

    load_dotenv_file(env_file)
    assert os.environ["MB_TEST_PRESET"] == "from-shell"


def test_a_missing_env_file_is_not_an_error(tmp_path, isolated_environ):
    assert load_dotenv_file(tmp_path / "absent.env") is False
