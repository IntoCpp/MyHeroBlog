import pytest
from pydantic import ValidationError

from microblogger.common.models import AccountConfig

SECRET_LIKE_VALUE = "abcd-efgh-ijkl-mnop"


def test_variable_names_are_accepted():
    account = AccountConfig(handle_env="BLUESKY_HANDLE", app_password_env="BLUESKY_APP_PASSWORD")

    assert account.handle_env == "BLUESKY_HANDLE"


@pytest.mark.parametrize("field", ["handle_env", "app_password_env"])
def test_a_value_in_place_of_a_name_is_refused_without_echoing_it(field):
    values = {"handle_env": "BLUESKY_HANDLE", "app_password_env": "BLUESKY_APP_PASSWORD"}
    values[field] = SECRET_LIKE_VALUE

    with pytest.raises(ValidationError) as excinfo:
        AccountConfig(**values)

    message = str(excinfo.value)
    assert "must be the name of an environment variable" in message
    assert SECRET_LIKE_VALUE not in message


@pytest.mark.parametrize("bad", ["micro-test.bsky.social", "@handle", "has space"])
def test_handles_and_spaces_are_refused(bad):
    with pytest.raises(ValidationError):
        AccountConfig(handle_env=bad, app_password_env="BLUESKY_APP_PASSWORD")
