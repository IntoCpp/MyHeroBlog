"""Bluesky adapter tests. No network: a fake client stands in for the atproto client."""

from types import SimpleNamespace

import httpx
import pytest
from atproto.exceptions import (
    BadRequestError,
    InvokeTimeoutError,
    LoginRequiredError,
    NetworkError,
    RateLimitExceededError,
    RequestException,
    UnauthorizedError,
)

from microblogger.publishing.bluesky import REDACTED, BlueskyPublisher, translate_error

PASSWORD = "abcd-efgh-ijkl-mnop"
HANDLE = "micro-test.bsky.social"


def _response(status: int):
    return SimpleNamespace(status_code=status, content=None, headers={})


class FakeClient:
    def __init__(self, login_error=None, post_error=None, profile=None):
        self.login_error = login_error
        self.post_error = post_error
        self.profile = profile or SimpleNamespace(handle=HANDLE, did="did:plc:test")
        self.logins: list[tuple] = []
        self.posts: list[str] = []

    def login(self, login, password, fetch_bsky_profile=True):
        self.logins.append((login, password, fetch_bsky_profile))
        if self.login_error:
            raise self.login_error
        return self.profile

    def send_post(self, text):
        self.posts.append(text)
        if self.post_error:
            raise self.post_error
        return SimpleNamespace(uri="at://did:plc:test/app.bsky.feed.post/1", cid="cid")


def _publisher(client: FakeClient) -> BlueskyPublisher:
    return BlueskyPublisher(HANDLE, PASSWORD, "https://bsky.social", client_factory=lambda url: client)


@pytest.mark.parametrize(
    "exc, code, permanent",
    [
        (NetworkError(), "network", False),
        (InvokeTimeoutError(), "network", False),
        (httpx.ConnectError("refused"), "network", False),
        (RateLimitExceededError(), "rate_limited", False),
        (RequestException(_response(503)), "server", False),
        (UnauthorizedError(), "auth", True),
        (LoginRequiredError(), "auth", True),
        (BadRequestError(), "rejected", True),
        (RequestException(_response(404)), "rejected", True),
        (ValueError("something new"), "unexpected", True),
    ],
    ids=[
        "network", "timeout", "transport", "rate-limit", "server-5xx",
        "unauthorized", "login-required", "bad-request", "other-4xx", "unknown",
    ],
)
def test_each_error_class_maps_to_transient_or_permanent(exc, code, permanent):
    result = translate_error(exc)

    assert result.ok is False
    assert result.error_code == code
    assert result.permanent is permanent


def test_error_messages_never_contain_the_password():
    result = translate_error(ValueError(f"login with {PASSWORD} failed"), (PASSWORD,))

    assert PASSWORD not in result.error_message
    assert REDACTED in result.error_message


def test_successful_post_returns_the_uri_and_logs_in_once():
    client = FakeClient()
    publisher = _publisher(client)

    first = publisher.publish("one")
    second = publisher.publish("two")

    assert first.ok and second.ok
    assert first.post_id == "at://did:plc:test/app.bsky.feed.post/1"
    assert client.posts == ["one", "two"]
    assert len(client.logins) == 1
    assert client.logins[0] == (HANDLE, PASSWORD, False)


def test_login_failure_is_reported_and_retried_on_the_next_publish():
    client = FakeClient(login_error=UnauthorizedError())
    publisher = _publisher(client)

    result = publisher.publish("hello")

    assert result.permanent is True
    assert result.error_code == "auth"
    assert client.posts == []

    client.login_error = None
    assert publisher.publish("hello").ok is True
    assert len(client.logins) == 2


def test_network_error_on_post_is_transient():
    publisher = _publisher(FakeClient(post_error=NetworkError()))

    result = publisher.publish("hello")

    assert result.permanent is False
    assert result.error_code == "network"


def test_healthcheck_logs_in_with_profile_and_never_prints_the_password():
    client = FakeClient()

    result = _publisher(client).healthcheck()

    assert result.ok is True
    assert client.logins == [(HANDLE, PASSWORD, True)]
    assert "status: ok" in result.details
    assert "account id: did:plc:test" in result.details
    assert all(PASSWORD not in line for line in result.details)


def test_failed_healthcheck_names_the_error_without_the_password():
    result = _publisher(FakeClient(login_error=UnauthorizedError())).healthcheck()

    assert result.ok is False
    assert any(line.startswith("status: failed (auth)") for line in result.details)
    assert all(PASSWORD not in line for line in result.details)
