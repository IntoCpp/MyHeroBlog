import pytest

from microblogger.blogger.config import require_credentials
from microblogger.common.errors import ConfigError
from microblogger.common.models import ProjectConfig


def _config() -> ProjectConfig:
    return ProjectConfig.model_validate(
        {
            "schema_version": 1,
            "platform": "bluesky",
            "account": {"handle_env": "MB_CFG_HANDLE", "app_password_env": "MB_CFG_PASSWORD"},
        }
    )


def test_both_variables_set_passes():
    require_credentials(_config(), {"MB_CFG_HANDLE": "a", "MB_CFG_PASSWORD": "b"})


def test_missing_variables_are_named_in_the_error():
    with pytest.raises(ConfigError, match="MB_CFG_HANDLE, MB_CFG_PASSWORD"):
        require_credentials(_config(), {})


def test_only_the_missing_one_is_named():
    with pytest.raises(ConfigError) as excinfo:
        require_credentials(_config(), {"MB_CFG_HANDLE": "a"})

    assert "MB_CFG_PASSWORD" in str(excinfo.value)
    assert "MB_CFG_HANDLE" not in str(excinfo.value)
