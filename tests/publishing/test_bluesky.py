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
        self.deleted: list[str] = []
        self.delete_error = None

    def login(self, login, password, fetch_bsky_profile=True):
        self.logins.append((login, password, fetch_bsky_profile))
        if self.login_error:
            raise self.login_error
        # As in the atproto SDK: the account DID used for posting comes from the profile fetch.
        self.me = self.profile if fetch_bsky_profile else None
        return self.me

    def delete_post(self, uri):
        self.deleted.append(uri)
        if self.delete_error:
            raise self.delete_error
        return True

    def send_post(self, text):
        if self.me is None:
            raise LoginRequiredError()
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
        (RequestException(_response(429)), "rate_limited", False),
        (RequestException(_response(503)), "server", False),
        (UnauthorizedError(), "auth", True),
        (LoginRequiredError(), "auth", True),
        (BadRequestError(), "rejected", True),
        (RequestException(_response(404)), "rejected", True),
        (ValueError("something new"), "unexpected", True),
    ],
    ids=[
        "network", "timeout", "transport", "rate-limit", "http-429", "server-5xx",
        "unauthorized", "login-required", "bad-request", "other-4xx", "unknown",
    ],
)
def test_each_error_class_maps_to_transient_or_permanent(exc, code, permanent):
    """Checks how each Bluesky/network error is classified: temporary (worth a retry) or permanent
    (stop, for example bad credentials or rejected content). See design 14, item 7.

    Expected: the error code and the permanent flag match the table in the parametrize list.
    If it fails: translate_error() classifies that error differently. A permanent error would be
    retried forever, or a temporary one would stop the run at once.
    """
    result = translate_error(exc)

    assert result.ok is False
    assert result.error_code == code
    assert result.permanent is permanent


def test_error_messages_never_contain_the_password():
    """Checks that a password echoed in an error message is masked before it is stored or logged.

    Expected: the password is absent and the REDACTED marker is present.
    If it fails: translate_error() no longer passes the message through mask_secrets().
    """
    result = translate_error(ValueError(f"login with {PASSWORD} failed"), (PASSWORD,))

    assert PASSWORD not in result.error_message
    assert REDACTED in result.error_message


def test_successful_post_returns_the_uri_and_logs_in_once():
    """Checks a normal session: two posts, one login (BL-20), and the post's address is returned
    so the ledger can record it.

    Expected: both texts are sent in order, the login happens once with the profile fetch off,
    and the first result carries the post address (uri).
    If it fails: the adapter logs in for every post (slow and rate-limited), or drops the post id.
    """
    client = FakeClient()
    publisher = _publisher(client)

    first = publisher.publish("one")
    second = publisher.publish("two")

    assert first.ok and second.ok
    assert first.post_id == "at://did:plc:test/app.bsky.feed.post/1"
    assert client.posts == ["one", "two"]
    assert len(client.logins) == 1
    assert client.logins[0] == (HANDLE, PASSWORD, True)


def test_login_failure_is_reported_and_retried_on_the_next_publish():
    """Checks that a failed login is reported as a permanent auth error, and that the next publish
    tries to log in again instead of staying stuck.

    Expected: the first result is permanent "auth" with no post sent. After the fake login is
    fixed, the next publish logs in again and succeeds.
    If it fails: a failed login is cached as if it worked, or it is retried as transient.
    """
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
    """Checks that a network failure while sending a post is marked temporary, so the runner
    retries it.

    Expected: error code "network" with permanent False.
    If it fails: the runner would not retry a post that failed only because the network dropped.
    """
    publisher = _publisher(FakeClient(post_error=NetworkError()))

    result = publisher.publish("hello")

    assert result.permanent is False
    assert result.error_code == "network"


def test_healthcheck_logs_in_with_profile_and_never_prints_the_password():
    """Checks the --testconn check: it logs in and reads the profile (no post), and the
    detail lines show the status and account id but never the password (BL-25, CLI-4).

    Expected: ok is True, one login with the profile fetch on, and no detail line contains the
    password.
    If it fails: the check posts or skips the profile read, or the password leaks into details.
    """
    client = FakeClient()

    result = _publisher(client).healthcheck()

    assert result.ok is True
    assert client.logins == [(HANDLE, PASSWORD, True)]
    assert "status: ok" in result.details
    assert "account id: did:plc:test" in result.details
    assert all(PASSWORD not in line for line in result.details)


def test_failed_healthcheck_names_the_error_without_the_password():
    """Checks that a failed --testconn explains the failure (status failed, auth) and does not
    print the password.

    Expected: ok is False, a detail line starts with "status: failed (auth)", and no line
    contains the password.
    If it fails: the failure reason is lost, or the password appears in the output.
    """
    result = _publisher(FakeClient(login_error=UnauthorizedError())).healthcheck()

    assert result.ok is False
    assert any(line.startswith("status: failed (auth)") for line in result.details)
    assert all(PASSWORD not in line for line in result.details)


DELETE_URI = "at://did:plc:test/app.bsky.feed.post/1"


def test_delete_post_removes_the_post_after_a_profile_login():
    """Checks that delete_post deletes the given post and logs in with the profile fetched.

    Expected: ok is True, the client received the AT URI, and the login fetched the profile.
    If it fails: delete_post does not reach the client, or the login skips the profile fetch
    that delete_post needs for the account DID.
    """
    client = FakeClient()
    result = _publisher(client).delete_post(DELETE_URI)

    assert result.ok is True
    assert client.deleted == [DELETE_URI]
    assert client.logins == [(HANDLE, PASSWORD, True)]


def test_delete_rate_limit_is_transient_so_the_run_can_stop_and_resume():
    """Checks that a rate limit on delete is reported as rate_limited and is not permanent.

    Expected: error_code "rate_limited", permanent False.
    If it fails: the run would treat the limit as a permanent error, or report it wrongly.
    """
    client = FakeClient()
    client.delete_error = RateLimitExceededError()
    result = _publisher(client).delete_post(DELETE_URI)

    assert result.ok is False
    assert result.error_code == "rate_limited"
    assert result.permanent is False


class FakeRepo:
    """Stands in for client.com.atproto.repo: list_records returns the scripted pages in order."""

    def __init__(self, pages, error=None):
        self.pages = list(pages)
        self.error = error
        self.calls: list[dict] = []

    def list_records(self, params):
        self.calls.append(dict(params))
        if self.error:
            raise self.error
        uris, cursor = self.pages.pop(0)
        records = [SimpleNamespace(uri=uri) for uri in uris]
        return SimpleNamespace(records=records, cursor=cursor)


def _with_repo(client: FakeClient, repo: FakeRepo) -> FakeClient:
    client.com = SimpleNamespace(atproto=SimpleNamespace(repo=repo))
    return client


def test_list_post_ids_reads_every_page_of_the_account_posts():
    """Checks that list_post_ids reads the account's post records page by page until the end.

    Setup: two pages, the first with a cursor. Expected: ok, the URIs of both pages in order, the
    second request carries the cursor, and every request asks for this account's posts only.
    If it fails: --delete-posts would leave posts after the first 100 on the account.
    """
    repo = FakeRepo([(["at://a/1", "at://a/2"], "next"), (["at://a/3"], None)])
    client = _with_repo(FakeClient(), repo)

    result = _publisher(client).list_post_ids()

    assert result.ok is True
    assert result.post_ids == ["at://a/1", "at://a/2", "at://a/3"]
    assert "cursor" not in repo.calls[0]
    assert repo.calls[1]["cursor"] == "next"
    assert all(c["repo"] == "did:plc:test" for c in repo.calls)
    assert all(c["collection"] == "app.bsky.feed.post" for c in repo.calls)


def test_list_post_ids_reports_an_error_as_a_result():
    """Checks that a listing failure is returned as a result, classified like other errors.

    Expected: ok False, error_code "network", permanent False; no exception.
    If it fails: the runner would crash instead of stopping cleanly before deleting anything.
    """
    client = _with_repo(FakeClient(), FakeRepo([], error=NetworkError()))

    result = _publisher(client).list_post_ids()

    assert result.ok is False
    assert result.error_code == "network"
    assert result.permanent is False
