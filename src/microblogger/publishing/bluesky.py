"""The Bluesky adapter (design §6.7, §7.2). Implements the Publisher interface with the atproto SDK.

This is the only module that imports atproto. It does no scheduling and no ledger work (BL-21).
Errors are returned as PublishResult values, never raised, so the runner can apply the retry rules.
"""

from collections.abc import Callable, Sequence
from typing import Any

import httpx
from atproto import Client, models
from atproto.exceptions import (
    BadRequestError,
    LoginRequiredError,
    NetworkError,
    RateLimitExceededError,
    RequestException,
    UnauthorizedError,
)

from microblogger.common.logging_setup import REDACTED, mask_secrets
from microblogger.publishing.base import (
    AccountRecord,
    HealthResult,
    LookupResult,
    PostListResult,
    PostRef,
    PublishResult,
    RecordKind,
    RecordListResult,
    ReplyTo,
)

__all__ = ["REDACTED", "BlueskyPublisher", "translate_error"]

POST_COLLECTION = "app.bsky.feed.post"  # the record type of a post in the account's repository
RECORD_COLLECTIONS: dict[str, str] = {
    "like": "app.bsky.feed.like",
    "repost": "app.bsky.feed.repost",
    "follow": "app.bsky.graph.follow",
}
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
        self._dids: dict[str, str] = {}  # handle -> account id (DID), resolved once per run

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

    def publish(
        self,
        text: str,
        reply_to: ReplyTo | None = None,
        quote: PostRef | None = None,
        mentions: Sequence[str] = (),
    ) -> PublishResult:
        """Send a post, a reply (reply_to) or a quote post (quote). mentions become links."""
        try:
            client = self._ensure_login()
            kwargs: dict[str, Any] = {"text": text}
            facets = self._mention_facets(client, text, mentions)
            if facets:
                kwargs["facets"] = facets
            if reply_to is not None:
                kwargs["reply_to"] = models.AppBskyFeedPost.ReplyRef(
                    root=_strong_ref(reply_to.root), parent=_strong_ref(reply_to.parent)
                )
            if quote is not None:
                kwargs["embed"] = models.AppBskyEmbedRecord.Main(record=_strong_ref(quote))
            response = client.send_post(**kwargs)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True, post_id=response.uri, cid=getattr(response, "cid", None))

    def like(self, target: PostRef) -> PublishResult:
        try:
            response = self._ensure_login().like(target.uri, target.cid)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True, post_id=response.uri)

    def repost(self, target: PostRef) -> PublishResult:
        try:
            response = self._ensure_login().repost(target.uri, target.cid)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True, post_id=response.uri)

    def follow(self, handle: str) -> PublishResult:
        try:
            client = self._ensure_login()
            response = client.follow(self._did_of(client, handle))
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True, post_id=response.uri)

    def unfollow(self, handle: str) -> PublishResult:
        """Delete every follow record of this account whose subject is handle's account."""
        try:
            client = self._ensure_login()
            did = self._did_of(client, handle)
            for record in self._records(client, "follow"):
                if record.subject == did:
                    client.delete_follow(record.uri)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        return PublishResult(ok=True)

    def delete_record(self, uri: str) -> PublishResult:
        """Delete a like, repost or follow of this account, by its AT URI."""
        deleters = {
            RECORD_COLLECTIONS["like"]: "delete_like",
            RECORD_COLLECTIONS["repost"]: "delete_repost",
            RECORD_COLLECTIONS["follow"]: "delete_follow",
            POST_COLLECTION: "delete_post",
        }
        collection = _collection_of(uri)
        if collection not in deleters:
            return PublishResult(
                ok=False,
                error_code="rejected",
                error_message=f"not a post, like, repost or follow record: {uri}",
                permanent=True,
            )
        try:
            deleted = getattr(self._ensure_login(), deleters[collection])(uri)
        except Exception as exc:
            return translate_error(exc, self._secrets)
        if deleted is False:
            return PublishResult(
                ok=False,
                error_code="rejected",
                error_message="the service did not confirm the deletion",
                permanent=True,
            )
        return PublishResult(ok=True, post_id=uri)

    def list_records(self, kind: RecordKind) -> RecordListResult:
        """The likes, reposts or follows of this account, page by page. Nothing is changed."""
        try:
            records = self._records(self._ensure_login(), kind)
        except Exception as exc:
            failed = translate_error(exc, self._secrets)
            return RecordListResult(
                ok=False,
                error_code=failed.error_code,
                error_message=failed.error_message,
                permanent=failed.permanent,
            )
        return RecordListResult(ok=True, records=records)

    def resolve_handle(self, handle: str) -> LookupResult:
        """The account id (DID) of a handle."""
        try:
            did = self._did_of(self._ensure_login(), handle)
        except Exception as exc:
            failed = translate_error(exc, self._secrets)
            return LookupResult(
                ok=False,
                error_code=failed.error_code,
                error_message=failed.error_message,
                permanent=failed.permanent,
            )
        return LookupResult(ok=True, value=did)

    def _did_of(self, client: Any, handle: str) -> str:
        handle = handle.removeprefix("@")
        if handle not in self._dids:
            self._dids[handle] = client.resolve_handle(handle).did
        return self._dids[handle]

    def _mention_facets(self, client: Any, text: str, handles: Sequence[str]) -> list[Any]:
        """A mention link for each "@handle" in text. A handle that cannot be resolved stays
        plain text: the post is still sent (a missing link is better than a missing post)."""
        facets = []
        encoded = text.encode("utf-8")
        for handle in handles:
            try:
                did = self._did_of(client, handle)
            except Exception:
                continue
            needle = f"@{handle.removeprefix('@')}".encode()
            start = encoded.find(needle)
            while start >= 0:
                end = start + len(needle)
                facets.append(
                    models.AppBskyRichtextFacet.Main(
                        index=models.AppBskyRichtextFacet.ByteSlice(byte_start=start, byte_end=end),
                        features=[models.AppBskyRichtextFacet.Mention(did=did)],
                    )
                )
                start = encoded.find(needle, end)
        return facets

    def _records(self, client: Any, kind: RecordKind) -> list[AccountRecord]:
        records: list[AccountRecord] = []
        cursor = None
        while True:
            params = {
                "repo": client.me.did,
                "collection": RECORD_COLLECTIONS[kind],
                "limit": PAGE_SIZE,
            }
            if cursor:
                params["cursor"] = cursor
            page = client.com.atproto.repo.list_records(params)
            for record in page.records:
                subject = _subject_of(getattr(record, "value", None))
                if subject:
                    records.append(AccountRecord(uri=record.uri, subject=subject))
            cursor = page.cursor
            if not cursor or not page.records:
                return records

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


def _strong_ref(ref: PostRef) -> Any:
    return models.ComAtprotoRepoStrongRef.Main(uri=ref.uri, cid=ref.cid)


def _collection_of(uri: str) -> str:
    """The collection of an AT URI: at://<did>/<collection>/<rkey>."""
    parts = uri.removeprefix("at://").split("/")
    return parts[1] if len(parts) >= 3 else ""


def _subject_of(value: Any) -> str | None:
    """The subject of a like or repost (the post URI) or of a follow (the DID)."""
    subject = value.get("subject") if isinstance(value, dict) else getattr(value, "subject", None)
    if isinstance(subject, str):
        return subject
    if isinstance(subject, dict):
        return subject.get("uri")
    return getattr(subject, "uri", None)
