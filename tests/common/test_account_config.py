import pytest
from conftest import character_data
from pydantic import ValidationError

from microblogger.common.models import CharacterConfig

SECRET_LIKE_VALUE = "abcd-efgh-ijkl-mnop"


def test_variable_names_are_accepted():
    """Checks that a character takes the names of environment variables (BL-25, MC-6).

    Expected: the names are stored as given.
    If it fails: CharacterConfig._is_variable_name() rejects a valid name.
    """
    character = CharacterConfig(**character_data("della"))

    assert character.handle_env == "MB_DELLA_HANDLE"


@pytest.mark.parametrize("field", ["handle_env", "app_password_env"])
def test_a_value_in_place_of_a_name_is_refused_without_echoing_it(field):
    """Checks the safety rule that stops a password from being typed into project.yaml (BL-25).

    Setup: a secret-like value is put in place of a variable name.
    Expected: refused, with the hint "must be the name of an environment variable", and the
    secret value does not appear in the error message (so it cannot reach the logs).
    If it fails: the error message echoes the input, or the name check was removed.
    """
    values = character_data("della")
    values[field] = SECRET_LIKE_VALUE

    with pytest.raises(ValidationError) as excinfo:
        CharacterConfig(**values)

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
        CharacterConfig(**character_data("della", handle_env=bad))


@pytest.mark.parametrize("raw, expected", [(1, "1"), ("  v2 ", "v2"), ("", None), (None, None)])
def test_regenerate_label_is_text(raw, expected):
    """Checks that the regenerate label is compared as text (MC-21): YAML reads 1 as a number.

    Expected: 1 -> "1", " v2 " -> "v2", empty or missing -> None.
    If it fails: a label typed as a number would never match the stored one, and the character
    would be regenerated on every run.
    """
    assert CharacterConfig(**character_data("della", regenerate=raw)).regenerate == expected
