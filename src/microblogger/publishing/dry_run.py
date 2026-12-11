"""DryRunPublisher: shows what a run would publish, and posts nothing (design §6.5, BL-31).

It satisfies the Publisher protocol, so it can stand in for a real adapter, but it never
calls a platform.
"""

import logging

from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.publishing.base import HealthResult, PostListResult, PublishResult

log = logging.getLogger(f"{LOGGER_NAME}.blogger")


class DryRunPublisher:
    def preview(self, entry_id: str, text: str) -> PublishResult:
        """Log the post that a real run would publish for this entry."""
        log.info("DRY RUN would publish %s: %s", entry_id, text)
        return PublishResult(ok=True)

    def publish(self, text: str) -> PublishResult:
        log.info("DRY RUN would publish: %s", text)
        return PublishResult(ok=True)

    def delete_post(self, post_id: str) -> PublishResult:
        log.info("DRY RUN would delete post: %s", post_id)
        return PublishResult(ok=True, post_id=post_id)

    def list_post_ids(self) -> PostListResult:
        return PostListResult(ok=True)

    def healthcheck(self) -> HealthResult:
        return HealthResult(ok=True, details=["dry run: no connection is made"])
