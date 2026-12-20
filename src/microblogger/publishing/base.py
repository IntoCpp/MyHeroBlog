"""The publisher interface (design §7.1, §16.5). The Blogger core depends only on these types.

Nothing in blogger/ imports a platform library. Each platform adapter implements Publisher.
One Publisher stands for one account: in MM mode the Blogger holds one per character.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

RecordKind = Literal["like", "repost", "follow"]


@dataclass(frozen=True)
class PostRef:
    """A published post: its id (on Bluesky, the AT URI) and its content id (CID)."""

    uri: str
    cid: str


@dataclass(frozen=True)
class ReplyTo:
    """Where a reply goes: the first post of the thread (root) and the post it answers (parent)."""

    root: PostRef
    parent: PostRef


@dataclass(frozen=True)
class PublishResult:
    ok: bool
    post_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    # True for errors that a retry cannot fix (rejected content, bad credentials). See design §6.4.
    permanent: bool = False
    # The content id of a new post (replies, quotes, likes and reposts that point to it need it).
    cid: str | None = None


@dataclass(frozen=True)
class PostListResult:
    """The posts of the account, as platform post ids (on Bluesky, AT URIs)."""

    ok: bool
    post_ids: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    permanent: bool = False


@dataclass(frozen=True)
class AccountRecord:
    """A like, repost or follow of the account. subject: the post URI, or the followed DID."""

    uri: str
    subject: str


@dataclass(frozen=True)
class RecordListResult:
    ok: bool
    records: list[AccountRecord] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    permanent: bool = False


@dataclass(frozen=True)
class LookupResult:
    """The answer to a lookup, such as the account id (DID) of a handle."""

    ok: bool
    value: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    permanent: bool = False


@dataclass(frozen=True)
class HealthResult:
    ok: bool
    details: list[str] = field(default_factory=list)  # redacted lines for --testconn


class Publisher(Protocol):
    def publish(
        self,
        text: str,
        reply_to: ReplyTo | None = None,
        quote: PostRef | None = None,
        mentions: Sequence[str] = (),
    ) -> PublishResult:
        """Post text. mentions: handles that appear in text as "@handle", to link (MC-26)."""
        ...

    def like(self, target: PostRef) -> PublishResult: ...

    def repost(self, target: PostRef) -> PublishResult: ...

    def follow(self, handle: str) -> PublishResult: ...

    def unfollow(self, handle: str) -> PublishResult:
        """Remove this account's follow of handle. ok (and no post_id) when there is none."""
        ...

    def delete_post(self, post_id: str) -> PublishResult: ...

    def delete_record(self, uri: str) -> PublishResult:
        """Delete a like, repost or follow record of this account."""
        ...

    def list_post_ids(self) -> PostListResult: ...

    def list_records(self, kind: RecordKind) -> RecordListResult: ...

    def resolve_handle(self, handle: str) -> LookupResult: ...

    def healthcheck(self) -> HealthResult: ...
