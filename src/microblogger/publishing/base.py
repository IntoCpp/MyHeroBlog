"""The publisher interface (design §7.1). The Blogger core depends only on these types.

Nothing in blogger/ imports a platform library. Each platform adapter implements Publisher.
"""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class PublishResult:
    ok: bool
    post_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    # True for errors that a retry cannot fix (rejected content, bad credentials). See design §6.4.
    permanent: bool = False


@dataclass(frozen=True)
class PostListResult:
    """The posts of the account, as platform post ids (on Bluesky, AT URIs)."""

    ok: bool
    post_ids: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    permanent: bool = False


@dataclass(frozen=True)
class HealthResult:
    ok: bool
    details: list[str] = field(default_factory=list)  # redacted lines for --testconn


class Publisher(Protocol):
    def publish(self, text: str) -> PublishResult: ...

    def delete_post(self, post_id: str) -> PublishResult: ...

    def list_post_ids(self) -> PostListResult: ...

    def healthcheck(self) -> HealthResult: ...
