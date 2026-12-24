"""The publish run, the delete run and the dry run (design §6.2, §6.4, §6.5, §16.5).

The loops take their clock and sleep function as parameters, so tests never wait.
"""

import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from microblogger.blogger.accounts import Accounts
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.render import render
from microblogger.blogger.scheduler import (
    catch_up_wait,
    due_time,
    effective_origin,
    held_back,
    is_missed,
    last_published_at,
    missed_entries,
    next_entry,
)
from microblogger.blogger.selection import describe, publishable
from microblogger.common.clock import utc_now
from microblogger.common.durations import format_duration
from microblogger.common.logging_setup import LOGGER_NAME, QUIET, log_verbose
from microblogger.common.models import Chronicle, ChronicleEntry, ProjectConfig
from microblogger.publishing.base import PostRef, PublishResult, ReplyTo
from microblogger.publishing.dry_run import DryRunPublisher

log = logging.getLogger(f"{LOGGER_NAME}.blogger")

# Waits before the second and the third attempt (design §6.4, decision 8).
RETRY_DELAYS_SECONDS = (5, 15)
MAX_ATTEMPTS = len(RETRY_DELAYS_SECONDS) + 1

EXIT_OK = 0
EXIT_FAILED = 1


def publish_with_retry(
    action: Callable[[], PublishResult],
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[PublishResult, int]:
    """Run one publishing action. Transient failures are retried; permanent ones are not
    (BL-14, BL-15). Returns the last result and the number of attempts made in this call.
    """
    attempts = 0
    while True:
        attempts += 1
        result = action()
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


class EntryPublisher:
    """Publishes one chronicle entry on its character's account (MC-25, MC-28)."""

    def __init__(
        self,
        chronicle: Chronicle,
        config: ProjectConfig,
        accounts: Accounts,
        ledger: LedgerFile,
    ) -> None:
        self.chronicle = chronicle
        self.config = config
        self.accounts = accounts
        self.ledger = ledger
        self._by_id = {entry.entry_id: entry for entry in chronicle.entries}

    def action(self, entry: ChronicleEntry) -> Callable[[], PublishResult]:
        """A function that publishes the entry once (called again on a transient failure)."""
        publisher = self.accounts.publisher(entry.character)
        kind = entry.kind
        if kind in ("post", "reply", "quote"):
            rendered = render(entry, self.chronicle, self.config, self.accounts.handles)
            for note in rendered.notes:
                log.warning("entry %s: %s", entry.entry_id, note)
            reply_to: ReplyTo | None = None
            quote: PostRef | None = None
            if kind == "reply":
                parent = self._ref(entry.target)
                root = self._ref(self._root_of(entry).entry_id)
                if parent is None or root is None:
                    return self._missing_target(entry)
                reply_to = ReplyTo(root=root, parent=parent)
            if kind == "quote":
                quote = self._ref(entry.target)
                if quote is None:
                    return self._missing_target(entry)
            return lambda: publisher.publish(
                rendered.text, reply_to=reply_to, quote=quote, mentions=rendered.mentions
            )
        if kind in ("like", "repost"):
            target = self._ref(entry.target)
            if target is None:
                return self._missing_target(entry)
            if kind == "like":
                return lambda: publisher.like(target)
            return lambda: publisher.repost(target)
        handle = self.accounts.handles.get(entry.target_character or "")
        if handle is None:
            return lambda: PublishResult(
                ok=False,
                error_code="config",
                error_message=f"no handle for character '{entry.target_character}'",
                permanent=True,
            )
        if kind == "follow":
            return lambda: publisher.follow(handle)
        return lambda: publisher.unfollow(handle)

    def _ref(self, entry_id: str | None) -> PostRef | None:
        if entry_id is None:
            return None
        recorded = self.ledger.get(entry_id)
        if recorded.platform_post_id is None or recorded.platform_post_cid is None:
            return None
        return PostRef(uri=recorded.platform_post_id, cid=recorded.platform_post_cid)

    def _root_of(self, entry: ChronicleEntry) -> ChronicleEntry:
        """The first post of a reply thread: follow the reply targets back."""
        current = self._by_id[entry.target] if entry.target else entry
        while current.kind == "reply" and current.target in self._by_id:
            current = self._by_id[current.target]
        return current

    @staticmethod
    def _missing_target(entry: ChronicleEntry) -> Callable[[], PublishResult]:
        message = f"the target {entry.target} has no published post in the ledger"
        return lambda: PublishResult(
            ok=False, error_code="target", error_message=message, permanent=True
        )


def run_publish(
    chronicle: Chronicle,
    ledger: LedgerFile,
    origin: datetime,
    config: ProjectConfig,
    accounts: Accounts,
    now: Callable[[], datetime] = utc_now,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Publish every due entry, in order, and stop at the first problem.

    A missed entry (due longer ago than catch_up_after) is published only when catch_up_spacing
    has passed since the last publish, and the run stops after it; the next run continues the
    catch-up (BL-32). Lateness never moves the schedule (BL-30).

    Returns EXIT_OK when nothing is due or everything is published, and EXIT_FAILED when an
    entry fails (BL-17, ERR-4). The ledger is saved after each entry outcome.
    """
    entries = publishable(chronicle, config)
    waiting = held_back(entries, ledger)
    if waiting:
        log_verbose(
            f"{len(waiting)} entries were added before the last published entry; they are held "
            "back until the story is reset (--delete-posts --yes, then --reset-ledger --yes)"
        )
    publisher = EntryPublisher(chronicle, config, accounts, ledger)
    while True:
        entry = next_entry(entries, ledger)
        if entry is None:
            log.info("all entries are published", extra=QUIET)
            return EXIT_OK

        previous = ledger.get(entry.entry_id)
        if previous.status == "failed" and previous.error_permanent:
            log.error(
                "entry %s failed permanently in an earlier run (%s). The error is in the "
                "ledger %s and must be reset: fix the cause, then set the entry's status to "
                "unpublished in that file.",
                entry.entry_id,
                previous.last_error,
                ledger.path,
            )
            return EXIT_FAILED

        due = due_time(effective_origin(origin, ledger.time_adjustment), entry)
        current = now()
        if due > current:
            log.info(
                "entry %s is due at %s; nothing is due yet",
                entry.entry_id,
                due.isoformat(),
                extra=QUIET,
            )
            return EXIT_OK
        log_verbose(f"entry {entry.entry_id}: due {due.isoformat()}, now {current.isoformat()}")
        missed = is_missed(due, current, config.publishing.catch_up_after)
        if missed:
            ready = catch_up_wait(
                current, last_published_at(ledger), config.publishing.catch_up_spacing
            )
            if ready is not None:
                log.info(
                    "entry %s is missed; catching up, next publish at %s",
                    entry.entry_id,
                    ready.isoformat(),
                    extra=QUIET,
                )
                return EXIT_OK

        result, attempts = publish_with_retry(publisher.action(entry), sleep)
        if result.ok:
            published_at = now()
            ledger.mark_published(
                entry.entry_id,
                config.platform,
                result.post_id,
                published_at,
                attempts,
                cid=result.cid,
                character=entry.character,
            )
            ledger.save()
            log.info(
                "published %s (%s) at %s", entry.entry_id, describe(entry), published_at.isoformat()
            )
            if missed:
                left = len(
                    missed_entries(
                        entries,
                        ledger,
                        effective_origin(origin, ledger.time_adjustment),
                        published_at,
                        config.publishing.catch_up_after,
                    )
                )
                log.info(
                    "catching up: %s was missed (due %s); %d missed entr%s left, one per %s",
                    entry.entry_id,
                    due.isoformat(),
                    left,
                    "y" if left == 1 else "ies",
                    format_duration(config.publishing.catch_up_spacing),
                )
                return EXIT_OK
            continue

        message = f"{result.error_code}: {result.error_message}"
        ledger.mark_failed(entry.entry_id, message, result.permanent, attempts)
        ledger.save()
        log.error("entry %s failed; the run stops here (%s)", entry.entry_id, message)
        if result.permanent:
            log.error(
                "the error is in the ledger %s and must be reset: fix the cause, then set the "
                "status of %s to unpublished in that file.",
                ledger.path,
                entry.entry_id,
            )
        else:
            log.info(
                "the error is in the ledger %s; the next run retries %s first.",
                ledger.path,
                entry.entry_id,
            )
        return EXIT_FAILED


def run_shift(
    chronicle: Chronicle,
    ledger: LedgerFile,
    origin: datetime,
    config: ProjectConfig,
    now: Callable[[], datetime] = utc_now,
) -> int:
    """--shift-missed: move the rest of the story by the lateness of the first missed entry,
    once, instead of catching up (BL-33). Publishes nothing. Changes nothing when no entry is
    missed."""
    entries = publishable(chronicle, config)
    current = now()
    start = effective_origin(origin, ledger.time_adjustment)
    missed = missed_entries(entries, ledger, start, current, config.publishing.catch_up_after)
    if not missed:
        log.info("no entry is missed; the story is on time and nothing is shifted")
        return EXIT_OK
    first = missed[0]
    shift = current - due_time(start, first)
    # Whole seconds, so the ledger stores a plain duration string.
    shift = timedelta(seconds=int(shift.total_seconds()))
    ledger.add_time_adjustment(shift)
    ledger.save()
    log.info(
        "story shifted by %s (%d missed entries); the time adjustment is now %s and %s is due "
        "at %s",
        format_duration(shift),
        len(missed),
        format_duration(ledger.time_adjustment),
        first.entry_id,
        due_time(effective_origin(origin, ledger.time_adjustment), first).isoformat(),
    )
    return EXIT_OK


def _did_in_uri(uri: str) -> str:
    """The account id of an AT URI: at://<did>/<collection>/<rkey>."""
    return uri.removeprefix("at://").split("/")[0]


class _DeleteStopped(Exception):
    """A deletion failed; the run stops (the message is already logged)."""


def run_delete(
    ledger: LedgerFile,
    accounts: Accounts,
    config: ProjectConfig,
    now: Callable[[], datetime] = utc_now,
) -> int:
    """Delete every post of every character account, and in MM mode the likes, reposts and
    follows that point to the story's characters (MC-30), so the story can start again.

    The accounts' own lists decide what is deleted, not the ledger: a post the operator removed
    by hand does not stop the run, and a post the ledger does not know is deleted too. When a
    deleted record belongs to a ledger entry, the entry is marked at once and saved, so a stopped
    run can continue later. When every account is clean, the entries whose record was already
    gone are marked as well, so --reset-ledger is allowed.

    The service counts a deletion as a third of a post toward its rate limit. On a rate-limit
    error the run stops and the operator is asked to run it again the next day (EXIT_FAILED).
    Other errors also stop it.
    """
    entry_of_record = {ledger.get(e).platform_post_id: e for e in ledger.undeleted_post_ids()}
    deleted = 0
    try:
        story_dids = _story_dids(accounts, config)
        for publisher, character_ids in accounts.groups():
            names = ", ".join(character_ids)
            listed = publisher.list_post_ids()
            if not listed.ok:
                log.error(
                    "could not list the posts of the account of %s (%s: %s); the run stops here.",
                    names,
                    listed.error_code,
                    listed.error_message,
                )
                return EXIT_FAILED
            log.info(
                "the account of %s has %d post(s); all of them are deleted",
                names,
                len(listed.post_ids),
            )
            for post_id in listed.post_ids:
                deleted += _delete_one(
                    ledger, entry_of_record, post_id, publisher.delete_post, now, deleted
                )
            if config.story_mode != "MM":
                continue
            own = {did for cid, did in story_dids.items() if cid in character_ids}
            for kind in ("like", "repost", "follow"):
                records = publisher.list_records(kind)
                if not records.ok:
                    log.error(
                        "could not list the %ss of the account of %s (%s: %s); the run stops "
                        "here.",
                        kind,
                        names,
                        records.error_code,
                        records.error_message,
                    )
                    return EXIT_FAILED
                for record in records.records:
                    subject = record.subject if kind == "follow" else _did_in_uri(record.subject)
                    if subject not in story_dids.values() or subject in own:
                        continue  # never touch a like or a follow of another account
                    deleted += _delete_one(
                        ledger, entry_of_record, record.uri, publisher.delete_record, now, deleted
                    )
    except _DeleteStopped:
        return EXIT_FAILED

    gone = ledger.undeleted_post_ids()
    for entry_id in gone:
        ledger.mark_deleted(entry_id, now())
        log.info(
            "the record of %s (%s) was no longer on the account; marked as deleted",
            entry_id,
            ledger.get(entry_id).platform_post_id,
        )
    if gone:
        ledger.save()
    log.info("all posts of the story's accounts are deleted (%d deletions in this run)", deleted)
    return EXIT_OK


def _story_dids(accounts: Accounts, config: ProjectConfig) -> dict[str, str]:
    """character id -> account id (DID) of every listed character, in MM mode only."""
    if config.story_mode != "MM":
        return {}
    dids: dict[str, str] = {}
    for character_id, handle in accounts.handles.items():
        found = accounts.publisher(character_id).resolve_handle(handle)
        if not found.ok or not found.value:
            log.error(
                "could not find the account of %s (%s: %s); nothing more is deleted.",
                character_id,
                found.error_code,
                found.error_message,
            )
            raise _DeleteStopped
        dids[character_id] = found.value
    return dids


def _delete_one(
    ledger: LedgerFile,
    entry_of_record: dict[str | None, str],
    uri: str,
    delete: Callable[[str], PublishResult],
    now: Callable[[], datetime],
    deleted_so_far: int,
) -> int:
    """Delete one record and record it in the ledger. Returns 1; raises _DeleteStopped."""
    entry_id = entry_of_record.get(uri)
    result = delete(uri)
    if result.ok:
        if entry_id is None:
            log.info("deleted a record that is not in the ledger (%s)", uri)
        else:
            ledger.mark_deleted(entry_id, now())
            ledger.save()
            log.info("deleted the record of %s (%s)", entry_id, uri)
        return 1
    if result.error_code == "rate_limited":
        log.error(
            "the service rate limit was reached after %d deletions in this run. The "
            "deletions so far are recorded. Run mb-blog --delete-posts --yes again "
            "tomorrow to continue.",
            deleted_so_far,
        )
    else:
        log.error(
            "could not delete %s (%s: %s); the run stops here. Deletions so far are recorded.",
            uri,
            result.error_code,
            result.error_message,
        )
    raise _DeleteStopped


def dry_run_line(
    entry: ChronicleEntry, chronicle: Chronicle, config: ProjectConfig, handles: dict[str, str]
) -> str:
    """What a dry run shows for one entry: character, kind, target and rendered text (MC-31)."""
    if entry.kind in ("post", "reply", "quote"):
        return f"{describe(entry)}: {render(entry, chronicle, config, handles).text}"
    return describe(entry)


def run_dry(
    chronicle: Chronicle,
    config: ProjectConfig,
    handles: dict[str, str],
    publisher: DryRunPublisher,
) -> int:
    """List every publishable entry in order without waiting, publishing, or writing (BL-31)."""
    entries = publishable(chronicle, config)
    for entry in entries:
        publisher.preview(entry.entry_id, dry_run_line(entry, chronicle, config, handles))
    log.info("dry run: %d entries listed; nothing was published or written", len(entries))
    return EXIT_OK
