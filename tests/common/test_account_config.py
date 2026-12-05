import pytest
from pydantic import ValidationError

from microblogger.common.models import AccountConfig

SECRET_LIKE_VALUE = "abcd-efgh-ijkl-mnop"


def test_variable_names_are_accepted():
    """Checks that the account section takes the names of environment variables (BL-25).

    Expected: the names are stored as given.
    If it fails: AccountConfig._is_variable_name() rejects a valid name.
    """
    account = AccountConfig(handle_env="BLUESKY_HANDLE", app_password_env="BLUESKY_APP_PASSWORD")

    assert account.handle_env == "BLUESKY_HANDLE"


@pytest.mark.parametrize("field", ["handle_env", "app_password_env"])
def test_a_value_in_place_of_a_name_is_refused_without_echoing_it(field):
    """Checks the safety rule that stops a password from being typed into project.yaml (BL-25).

    Setup: a secret-like value is put in place of a variable name.
    Expected: refused, with the hint "must be the name of an environment variable", and the
    secret value does not appear in the error message (so it cannot reach the logs).
    If it fails: the error message echoes the input, or the name check was removed.
    """
    values = {"handle_env": "BLUESKY_HANDLE", "app_password_env": "BLUESKY_APP_PASSWORD"}
    values[field] = SECRET_LIKE_VALUE

    with pytest.raises(ValidationError) as excinfo:
        AccountConfig(**values)

    message = str(excinfo.value)
    assert "must be the name of an environment variable" in message
    assert SECRET_LIKE_VALUE not in message


@pytest.mark.parametrize("bad", ["micro-test.bsky.social", "@handle", "has space"])
def test_handles_and_spaces_are_refused(bad):
    """Checks that a Bluesky handle or a value with spaces is not accepted as a variable name.

    Expected: ValidationError for "micro-test.bsky.social", "@handle" and "has space".
    If it fails: the variable-name pattern (ENV_NAME) was loosened. A handle typed in the wrong
    field would then be accepted.
    """
    with pytest.raises(ValidationError):
        AccountConfig(handle_env=bad, app_password_env="BLUESKY_APP_PASSWORD")
