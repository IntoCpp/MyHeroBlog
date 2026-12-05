"""The publish run and the dry run (design §6.2, §6.4, §6.5).

Both loops take their clock and sleep function as parameters, so tests never wait.
"""

import logging
import time
from collections.abc import Callable
from datetime import datetime

from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.scheduler import due_time, effective_origin, next_entry
from microblogger.common.clock import utc_now
from microblogger.common.durations import format_duration
from microblogger.common.logging_setup import LOGGER_NAME, log_verbose
from microblogger.common.models import Chronicle
from microblogger.publishing.base import Publisher, PublishResult
from microblogger.publishing.dry_run import DryRunPublisher

log = logging.getLogger(f"{LOGGER_NAME}.blogger")

# Waits before the second and the third attempt (design §6.4, decision 8).
RETRY_DELAYS_SECONDS = (5, 15)
MAX_ATTEMPTS = len(RETRY_DELAYS_SECONDS) + 1

EXIT_OK = 0
EXIT_FAILED = 1


def publish_with_retry(
    publisher: Publisher,
    text: str,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[PublishResult, int]:
    """Publish one post. Transient failures are retried; permanent ones are not (BL-14, BL-15).

    Returns the last result and the number of attempts made in this call.
    """
    attempts = 0
    while True:
        attempts += 1
        result = publisher.publish(text)
        if result.ok or result.permanent:
            return result, attempts
        log.error(
            "publish attempt %d of %d failed (%s): %s",
            attempts,
            MAX_ATTEMPTS,
            result.error_code,
            result.error_message,
        )
        if attempts >= MAX_ATTEMPTS:
            return result, attempts
        delay = RETRY_DELAYS_SECONDS[attempts - 1]
        log.info("retrying in %d seconds", delay)
        sleep(delay)


def run_publish(
    chronicle: Chronicle,
    ledger: LedgerFile,
    origin: datetime,
    platform: str,
    publisher: Publisher,
    now: Callable[[], datetime] = utc_now,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Publish every due entry, in order, and stop at the first problem.

    Returns EXIT_OK when nothing is due or everything is published, and EXIT_FAILED when an
    entry fails (BL-17, ERR-4). The ledger is saved after each entry outcome.
    """
    while True:
        entry = next_entry(chronicle, ledger)
        if entry is None:
            log.info("all entries are published")
            return EXIT_OK

        previous = ledger.get(entry.entry_id)
        if previous.status == "failed" and previous.error_permanent:
            log.error(
                "entry %s failed permanently in an earlier run (%s). Fix the cause, then set "
                "its status to unpublished in publication-ledger.yaml to retry it.",
                entry.entry_id,
                previous.last_error,
            )
            return EXIT_FAILED

        due = due_time(effective_origin(origin, ledger.time_adjustment), entry)
        current = now()
        if due > current:
            log.info(
                "entry %s is due at %s; nothing is due yet", entry.entry_id, due.isoformat()
            )
            return EXIT_OK
        log_verbose(f"entry {entry.entry_id}: due {due.isoformat()}, now {current.isoformat()}")

        result, attempts = publish_with_retry(publisher, entry.text, sleep)
        if result.ok:
            published_at = now()
            ledger.mark_published(
                entry.entry_id, platform, result.post_id, published_at, attempts
            )
            ledger.add_time_adjustment(published_at - due)
            ledger.save()
            log.info(
                "published %s at %s; time adjustment is now %s",
                entry.entry_id,
                published_at.isoformat(),
                format_duration(ledger.time_adjustment),
            )
            continue

        message = f"{result.error_code}: {result.error_message}"
        ledger.mark_failed(entry.entry_id, message, result.permanent, attempts)
        ledger.save()
        log.error("entry %s failed; the run stops here (%s)", entry.entry_id, message)
        return EXIT_FAILED


def run_dry(chronicle: Chronicle, publisher: DryRunPublisher) -> int:
    """List every entry in order without waiting, publishing, or writing anything (BL-31)."""
    for entry in chronicle.entries:
        publisher.preview(entry.entry_id, entry.text)
    log.info(
        "dry run: %d entries listed; nothing was published or written", len(chronicle.entries)
    )
    return EXIT_OK
