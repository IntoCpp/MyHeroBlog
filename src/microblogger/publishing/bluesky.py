"""The Bluesky adapter (design §6.7, §7.2). Implements the Publisher interface with the atproto SDK.

This is the only module that imports atproto. It does no scheduling and no ledger work (BL-21).
Errors are returned as PublishResult values, never raised, so the runner can apply the retry rules.
"""

from collections.abc import Callable
from typing import Any

import httpx
from atproto import Client
from atproto.exceptions import (
    BadRequestError,
    LoginRequiredError,
    NetworkError,
    RateLimitExceededError,
    RequestException,
    UnauthorizedError,
)

from microblogger.common.logging_setup import REDACTED, mask_secrets
from microblogger.publishing.base import HealthResult, PostListResult, PublishResult

__all__ = ["REDACTED", "BlueskyPublisher", "translate_error"]

POST_COLLECTION = "app.bsky.feed.post"  # the record type of a post in the account's repository
PAGE_SIZE = 100  # the largest page listRecords allows


def translate_error(exc: BaseException, secrets: tuple[str, ...] = ()) -> PublishResult:
    """Map an atproto or transport error to a PublishResult (design §14 item 7, decided in Phase 4).

    Transient (permanent=False): network failures and timeouts (NetworkError covers 409, 413, 502),
    rate limits (429), and server errors (5xx). The runner retries these.
    Permanent (permanent=True): authentication (401, 403, login required), rejected requests and
    content (400, other 4xx), and any error this module does not recognise, so that an unknown
    failure stops the run instead of retrying forever.
    """
    code, permanent = _classify(exc)
    message = mask_secrets(str(exc) or type(exc).__name__, secrets)
    return PublishResult(ok=False, error_code=code, error_message=message, permanent=permanent)


def _classify(exc: BaseException) -> tuple[str, bool]:
    if isinstance(exc, (NetworkError, httpx.TransportError)):
        return "network", False
    if isinstance(exc, RateLimitExceededError):
        return "rate_limited", False
    if isinstance(exc, (UnauthorizedError, LoginRequiredError)):
        return "auth", True
    if isinstance(exc, BadRequestError):
        return "rejected", True
    if isinstance(exc, RequestException):
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 429:
            return "rate_limited", False
        if status == 429:
            return "rate_limited", False
        if status is not None and status >= 500:
            return "server", False
        return "rejected", True
    return "unexpected", True


class BlueskyPublisher:
    def __init__(
        self,
        handle: str,
        app_password: str,
        service_url: str,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._handle = handle
        self._password = app_password
        self._service_url = service_url
        self._factory = client_factory or Client
        self._client: Any = None  # logged in once per run, on the first post (BL-20)

    @property
    def _secrets(self) -> tuple[str, ...]:
        return (self._password,)

    def _ensure_login(self) -> Any:
        if self._client is None:
            client = self._factory(self._service_url)
            # The profile fetch is needed: send_post and delete_post take the account DID from it.
            # Without it the SDK raises LoginRequiredError ("you must be logged in").
            client.login(self._handle, self._password, fetch_bsky_profile=True)
            self._client = client
        return self._client

    def publish(self, text: str) -> PublishResult:
        try:
            response = self._ensure_login().send_post(text=text)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True, post_id=response.uri)

    def delete_post(self, post_id: str) -> PublishResult:
        """Delete one post of this account. post_id is the AT URI stored in the ledger."""
        try:
            deleted = self._ensure_login().delete_post(post_id)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        if not deleted:
            return PublishResult(
                ok=False,
                error_code="rejected",
                error_message="the service did not confirm the deletion",
                permanent=True,
            )
        return PublishResult(ok=True, post_id=post_id)

    def list_post_ids(self) -> PostListResult:
        """Every post record of this account (replies included), read page by page.

        Reposts and likes are other record types and are not listed. Nothing is changed.
        """
        try:
            client = self._ensure_login()
            post_ids: list[str] = []
            cursor = None
            while True:
                params = {"repo": client.me.did, "collection": POST_COLLECTION, "limit": PAGE_SIZE}
                if cursor:
                    params["cursor"] = cursor
                page = client.com.atproto.repo.list_records(params)
                post_ids.extend(record.uri for record in page.records)
                cursor = page.cursor
                if not cursor or not page.records:
                    return PostListResult(ok=True, post_ids=post_ids)
        except Exception as exc:
            failed = translate_error(exc, self._secrets)
            return PostListResult(
                ok=False,
                error_code=failed.error_code,
                error_message=failed.error_message,
                permanent=failed.permanent,
            )

    def healthcheck(self) -> HealthResult:
        """Log in and read the profile. Posts nothing (BL-25, CLI-4). Never returns the password."""
        details = [
            f"service: {self._service_url}",
            f"handle: {self._handle}",
            "request: login and profile fetch (no post)",
        ]
        try:
            client = self._factory(self._service_url)
            profile = client.login(self._handle, self._password, fetch_bsky_profile=True)
        except Exception as exc:
            result = translate_error(exc, self._secrets)
            details.append(f"status: failed ({result.error_code}): {result.error_message}")
            return HealthResult(ok=False, details=details)

        details.append("status: ok")
        did = getattr(profile, "did", None)
        if did:
            details.append(f"account id: {did}")
        return HealthResult(ok=True, details=details)
