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

from microblogger.publishing.base import HealthResult, PublishResult

REDACTED = "***"


def translate_error(exc: BaseException, secrets: tuple[str, ...] = ()) -> PublishResult:
    """Map an atproto or transport error to a PublishResult (design §14 item 7, decided in Phase 4).

    Transient (permanent=False): network failures and timeouts (NetworkError covers 409, 413, 502),
    rate limits (429), and server errors (5xx). The runner retries these.
    Permanent (permanent=True): authentication (401, 403, login required), rejected requests and
    content (400, other 4xx), and any error this module does not recognise, so that an unknown
    failure stops the run instead of retrying forever.
    """
    code, permanent = _classify(exc)
    message = _redact(str(exc) or type(exc).__name__, secrets)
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
        if status is not None and status >= 500:
            return "server", False
        return "rejected", True
    return "unexpected", True


def _redact(text: str, secrets: tuple[str, ...]) -> str:
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    return text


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
        self._factory = client_factory or (lambda base_url: Client(base_url))
        self._client: Any = None  # logged in once per run, on the first post (BL-20)

    @property
    def _secrets(self) -> tuple[str, ...]:
        return (self._password,)

    def publish(self, text: str) -> PublishResult:
        try:
            if self._client is None:
                client = self._factory(self._service_url)
                client.login(self._handle, self._password, fetch_bsky_profile=False)
                self._client = client
            response = self._client.send_post(text=text)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True, post_id=response.uri)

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
