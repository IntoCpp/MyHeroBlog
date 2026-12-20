"""DryRunPublisher: shows what a run would publish, and posts nothing (design §6.5, BL-31).

It satisfies the Publisher protocol, so it can stand in for a real adapter, but it never
calls a platform.
"""

import logging
from collections.abc import Sequence

from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.publishing.base import (
    HealthResult,
    LookupResult,
    PostListResult,
    PostRef,
    PublishResult,
    RecordKind,
    RecordListResult,
    ReplyTo,
)

log = logging.getLogger(f"{LOGGER_NAME}.blogger")


class DryRunPublisher:
    def preview(self, entry_id: str, line: str) -> PublishResult:
        """Log what a real run would publish for this entry (MC-31)."""
        log.info("DRY RUN would publish %s: %s", entry_id, line)
        return PublishResult(ok=True)

    def publish(
        self,
        text: str,
        reply_to: ReplyTo | None = None,
        quote: PostRef | None = None,
        mentions: Sequence[str] = (),
    ) -> PublishResult:
        log.info("DRY RUN would publish: %s", text)
        return PublishResult(ok=True)

    def like(self, target: PostRef) -> PublishResult:
        log.info("DRY RUN would like: %s", target.uri)
        return PublishResult(ok=True)

    def repost(self, target: PostRef) -> PublishResult:
        log.info("DRY RUN would repost: %s", target.uri)
        return PublishResult(ok=True)

    def follow(self, handle: str) -> PublishResult:
        log.info("DRY RUN would follow: %s", handle)
        return PublishResult(ok=True)

    def unfollow(self, handle: str) -> PublishResult:
        log.info("DRY RUN would unfollow: %s", handle)
        return PublishResult(ok=True)

    def delete_post(self, post_id: str) -> PublishResult:
        log.info("DRY RUN would delete post: %s", post_id)
        return PublishResult(ok=True, post_id=post_id)

    def delete_record(self, uri: str) -> PublishResult:
        log.info("DRY RUN would delete record: %s", uri)
        return PublishResult(ok=True, post_id=uri)

    def list_post_ids(self) -> PostListResult:
        return PostListResult(ok=True)

    def list_records(self, kind: RecordKind) -> RecordListResult:
        return RecordListResult(ok=True)

    def resolve_handle(self, handle: str) -> LookupResult:
        return LookupResult(ok=True, value=f"did:dry-run:{handle}")

    def healthcheck(self) -> HealthResult:
        return HealthResult(ok=True, details=["dry run: no connection is made"])
