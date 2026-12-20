from types import SimpleNamespace

import pytest
from conftest import character_data

from microblogger.common.errors import ConfigError
from microblogger.common.models import CharacterConfig
from microblogger.publishing.bluesky import BlueskyPublisher
from microblogger.publishing.factory import make_publisher

HANDLE_VAR = "MB_DELLA_HANDLE"
PASSWORD_VAR = "MB_DELLA_PASSWORD"
SECRET_VALUE = "abcd-efgh-ijkl-mnop"


def _character() -> CharacterConfig:
    return CharacterConfig(**character_data("della"))


class _Client:
    def __init__(self):
        self.logins = []

    def login(self, login, password, fetch_bsky_profile=True):
        self.logins.append((login, password))
        return SimpleNamespace(did="did:plc:test")

    def send_post(self, text, **kwargs):
        return SimpleNamespace(uri="at://post/1", cid="cid")


def test_unsupported_platform_is_refused():
    """Checks that the factory refuses a platform it does not support, rather than guessing.

    Expected: ConfigError "unsupported platform 'mastodon'".
    If it fails: make_publisher() would build a publisher for a platform that has no adapter.
    """
    with pytest.raises(ConfigError, match="unsupported platform 'mastodon'"):
        make_publisher("mastodon", _character(), {})


def test_missing_variables_are_named_and_no_value_is_printed():
    """Checks that when a credential variable is missing, the error names only that variable.
    The value of the variable that is set (the handle) is not shown.

    Expected: ConfigError naming the password variable, and neither the handle variable's name
    nor its value appears.
    If it fails: the error lists set variables too, or it prints a value.
    """
    env = {HANDLE_VAR: "micro-test.bsky.social"}

    with pytest.raises(ConfigError) as excinfo:
        make_publisher("bluesky", _character(), env)

    message = str(excinfo.value)
    assert PASSWORD_VAR in message
    assert HANDLE_VAR not in message
    assert "micro-test.bsky.social" not in message


def test_publisher_uses_the_values_from_the_environment():
    """Checks that the publisher is built from the variables named for the character, with the
    values read from the environment, and that it can publish.

    Expected: a BlueskyPublisher that logs in with the handle and password from the environment.
    If it fails: the factory reads the wrong variable, or passes values in the wrong order.
    """
    client = _Client()
    env = {HANDLE_VAR: "micro-test.bsky.social", PASSWORD_VAR: SECRET_VALUE}

    publisher = make_publisher("bluesky", _character(), env, client_factory=lambda url: client)

    assert isinstance(publisher, BlueskyPublisher)
    assert publisher.publish("hello").ok is True
    assert client.logins == [("micro-test.bsky.social", SECRET_VALUE)]
