# blogger

The Blogger, the `mb-blog` command. It reads the Story Chronicle and publishes the entries that are due (posts, replies, quotes, likes, reposts, follows, unfollows), each on its character's account, through the publisher interface. It records each outcome in the publication ledger, so that no entry is posted twice.

This readme is the summary for the folder. The design details are in the section at the end of this file, and the root README's Design section links here.

## Modules

| Module | Responsibility |
| --- | --- |
| `cli.py` | Command line (`mb-blog`): modes `publish`, `--dry-run`, `--shift-missed`, `--delete-posts --yes`, `--reset-ledger --yes`, and `--testconn`. Checks argument rules, loads `.env`, loads `project.yaml` with `common/project.py`, sets up logging (deferred header in publish mode), maps errors to exit codes. |
| `config.py` | `require_origin`: checked only for a publish run, because a dry run does not need a start time. |
| `accounts.py` | `Accounts`: character id → publisher and → handle. `build_accounts` makes one publisher per account (characters that share an account share it); `require_all_credentials` names every missing variable of every listed character (publish run, `--testconn`, `--delete-posts`). |
| `selection.py` | `publishable(chronicle, config)`: the entries this project publishes (character listed; posts only outside MM; a reaction needs a publishable target and a listed target character). `describe(entry)` for log lines. Pure. |
| `render.py` | `render(entry, chronicle, config, handles)`: the published text. SM prefix `Name: `; `@{id}` → `Name (@handle)` with a mention link in MM, plain name otherwise; on overflow links are removed from the end, then the text is cut with `…` (MC-26, MC-27). Pure. |
| `ledger.py` | `LedgerFile`: loads, creates, and saves `publication-ledger.yaml`. Gives each entry's state (unpublished when absent), records outcomes, adds a manual shift to the time adjustment (`--shift-missed`), and resets. Refuses a ledger for another story. |
| `scheduler.py` | Pure functions: `effective_origin`, `due_time`, `next_entry`, `held_back`, and the catch-up helpers `is_missed`, `last_published_at`, `catch_up_wait`, `missed_entries`, `catch_up_end`. No I/O. |
| `runner.py` | `run_publish` (the publish loop), `EntryPublisher` (the platform call for each kind of entry), `publish_with_retry` (3 attempts, waits of 5 s and 15 s, injected sleep), `run_delete` (`--delete-posts`), `run_dry` (lists every entry in order), and `run_shift` (`--shift-missed`). |
| `step.py` | `run_step`: one publish step for the GUI and the script (design §18.9). Takes the project lock (`common/lock.py`), runs one `mb-blog` run, and auto-continues when needed. Returns a `StepResult` (busy, blocked, done, error, next_entry, nothing_due); `python -m microblogger.blogger.step PROJECT_DIR --json` prints it as the last line. |
| `__main__.py` | Makes `python -m microblogger.blogger` run `mb-blog`. |

## How they interact

```text
cli.main
  -> _publish (normal)
       project.load_project -> config.require_origin
       accounts.require_all_credentials -> accounts.build_accounts (one publisher per account)
       ledger.LedgerFile.load_or_create
       runner.run_publish(chronicle, ledger, origin, config, accounts)
            entries = selection.publishable(chronicle, config)
            loop:
              scheduler.next_entry(entries)   (first unpublished entry after the last published)
              permanent failure on record?    -> exit 1, nothing posted
              scheduler.due_time(effective_origin)
              not due yet?                    -> one quiet log line, exit 0 (CLI-7, MC-32)
              EntryPublisher.action(entry)    -> render, then publish / like / repost /
                                                 follow / unfollow on the character's account
              runner.publish_with_retry
              missed (due < now - catch_up_after)? -> published only when catch_up_spacing has
                                                 passed since the last publish; run stops after it
              ok:     mark_published (post id, CID, character), save
              failed: mark_failed, save; exit 1 (BL-17)
  -> _publish (dry run)
       runner.run_dry -> DryRunPublisher.preview for every publishable entry; no waiting, no writes
  -> _delete
       runner.run_delete -> per account: every post; in MM also the likes, reposts and follows
                            that point to the story's characters
  -> _reset
       ledger.LedgerFile.load (story check) -> reset -> save
```

The runner takes its clock (`now`) and its sleep function as parameters, so tests run without waiting. The publisher is injected too. Nothing in this folder imports a platform library (BL-18, BL-19).

## Behaviour

- **Catch-up (BL-30, BL-32).** A late publish does not move the schedule. An entry due more than `catch_up_after` (default 30m) ago is missed: missed entries are published one per `catch_up_spacing` (default 10m), and a run stops after publishing one. `--shift-missed` moves the rest of the story once by the lateness of the first missed entry (BL-33).
- **Order and no skipping (BL-6, BL-12).** Entries are posted in chronicle order. A failed entry is retried before anything after it.
- **Held back (MC-29).** An unpublished entry placed before the last published one (added by a later part or a regeneration) is not published: the run continues after the last published entry, and a verbose line counts the held-back entries. A reset (`--delete-posts --yes`, then `--reset-ledger --yes`) publishes them in order.
- **Several characters (MC-24 to MC-28).** Only listed characters are published; a removed character's entries stay in the chronicle. Outside MM mode only posts are published. A reply needs its target's post id and CID in the ledger, and its thread root (found by following the reply targets back); a missing target is a permanent failure.
- **Short log (MC-32).** "nothing is due yet" and "all entries are published" are logged with `extra=QUIET`, so an idle run writes one line and no header.
- **Retry (BL-14, BL-15).** Transient failures are retried up to 3 times in the same run. Permanent failures are not retried. A permanent failure is stored with `error_permanent: true`, and later runs stop at that entry until the operator fixes the cause and sets its status back to `unpublished`.
- **Saves after each outcome (BL-7).** A crash loses at most the post in flight.
- **Dry run.** Uses the same chronicle checks, lists every entry, and writes nothing. It does not create a ledger.
- **Reset (BL-27 to BL-29).** Needs `--yes`. Sets every entry to `unpublished` and the time adjustment to `0s`. The chronicle is read only to check the story id, and it is never changed.
- **Auto-continue (optional, off by default).** A publish run with `auto_continue: true` in `project.yaml` first counts the chronicle entries the ledger does not record as published. If the count is below `continue_when_unpublished_below` (default 5), it runs one `mb-generate` part (`generator/pipeline.py`) and then publishes from the updated chronicle. It is never run in a dry run. A failure of that part is logged as `auto-continue failed` and publishing goes on. Its AI calls are counted in `generation-usage.yaml` like any other run.

## Status

Revision 5 added catch-up, `--shift-missed`, disabled characters (publish and `--testconn` use `enabled_only()`, `--delete-posts` the full configuration) and `step.py`. Revision 4 added multi-character publishing (`accounts.py`, `selection.py`, `render.py`, design §16.5). Phase 3 (fake publisher) is complete. Phase 4 adds the Bluesky publisher (through `publishing/factory.py`), the credential check before a publish run (BL-25), and a real `--testconn` (login and profile read, no post). The one live check, `--testconn` against a real test account, is run by the operator (see `docs/bluesky_how.md` section 6).

---

## Design details (moved from design.md in Phase 5)

### 6. Blogger

### 6.1 CLI

```text
mb-blog PROJECT_DIR [-v] [--dry-run | --testconn | --delete-posts --yes | --reset-ledger --yes]
```

| Option | Meaning |
| --- | --- |
| `PROJECT_DIR` | project folder (CLI-2) |
| `-v`, `--verbose` | verbose output (CLI-3) |
| `--dry-run` | accelerated dry run: no timeline, no waiting, nothing published or written; the would-be posts are shown (BL-31, CLI-8) |
| `--testconn` | check credentials and connectivity; no chronicle needed; no ledger change (CLI-4) |
| `--delete-posts` | delete **every post of every character's account**, to start the story again. In MM mode also the likes and reposts of posts of the story's characters, and the follows of the other characters; never a follow of another account (MC-30). The account's list of posts (`Publisher.list_post_ids`) decides what is deleted, not the ledger: a post removed by hand does not stop the run, and a post the ledger does not know is deleted too. A deleted post that belongs to a ledger entry is recorded (`deleted_at`) and saved at once; when the account is empty, the entries whose post was already gone are marked as well. Stops at a rate-limit error (exit 1): the service counts a deletion as a third of a post, so the operator runs it again the next day. If the account cannot be listed, nothing is deleted (exit 1). Refused when `dry_run: true`. Use it only with an account that holds nothing but the story. |
| `--reset-ledger` | restore every ledger entry to `unpublished` and `time_adjustment` to `0s` (BL-27). Refused (exit 1) while an entry still has a post that is not deleted, because the reset forgets the post IDs and the next publish would post again. |
| `--yes` | required with `--reset-ledger` and with `--delete-posts` (BL-29, CLI-5) |

Modes:

- Default (no flag): publish run.
- `--dry-run`, `--testconn`, `--delete-posts`, and `--reset-ledger` are mutually exclusive. Implemented with an argparse mutually exclusive group over those four options.
- `--reset-ledger` without `--yes`: parser error, exit 2, message: "--reset-ledger requires --yes".
- `--delete-posts` without `--yes`: parser error ("--delete-posts requires --yes").
- `--yes` alone: parser error ("--yes is only valid with --reset-ledger or --delete-posts").
- `dry_run: true` in `project.yaml` selects the same mode as `--dry-run`.

### 6.2 Publish run (`blogger/runner.py`)

```text
config    = load ProjectConfig                  (BL-1; fail fast)
chronicle = load Chronicle                      (BL-2; fail fast; file must exist)
ledger    = load Ledger; create if missing      (BL-3)
check ledger.story_id == chronicle.story.id     (§7.4; LedgerMismatchError)
require config.publishing.origin                (normal run only; §7.3; ConfigError)
require credentials present                     (normal run only; BL-25; names the env var)
publisher = factory.make_publisher(config)      (BL-10)
loop:
    entry = first entry in chronicle order whose status is not published   (BL-6, BL-13)
    if no entry: log "all entries published" -> done
    now = utc_now()                             (injected)
    effective_origin = publishing.origin + ledger.time_adjustment          (BL-30)
    entry_due = due_time(effective_origin, entry)
    if entry_due > now:
        if nothing published yet in this run: log "too early; nothing due" -> return 0   (CLI-7)
        else: done (remaining entries are not due; next run continues)
    if is_missed(entry_due, now, catch_up_after) and catch_up_wait(...) > 0:
        log "entry X is missed; catching up, next publish at ..." (quiet) -> return 0  (BL-32)
    result = publish_with_retry(publisher, entry.text)                     (§6.4)
    if result.ok:
        published_at = utc_now()
        ledger.mark_published(entry.id, post_id, published_at)
        ledger.save()                                                      (BL-7)
        if the entry was missed: log "catching up ..." -> return 0         (one per spacing)
    else:
        ledger.mark_failed(entry.id, error)
        ledger.save()
        break                                                              (BL-17)
report summary; exit 1 if any entry is failed                              (ERR-4)
```

The loop re-checks due time before each publish. A late publish does not change `time_adjustment` (BL-30); a run stops after a missed entry, so missed entries never come out in a burst (BL-32). Entries are never skipped (BL-12).

The ledger is saved after each entry, so a crash loses at most the in-flight post. The "duplicate after crash" case is accepted (BL-16, decision 15).

### 6.3 Scheduler (`blogger/scheduler.py`)

Catch-up and `--shift-missed` follow `docs/design.md` §18.1–§18.3 (built in revision 5).

Pure functions, no I/O:

```python
def effective_origin(origin: datetime, time_adjustment: timedelta) -> datetime: ...
def due_time(origin: datetime, entry: ChronicleEntry) -> datetime: ...
    # origin is the effective origin: publishing.origin + time adjustment
def next_entry(entries: list[ChronicleEntry], ledger: LedgerFile) -> ChronicleEntry | None: ...
    # first entry after the last published one whose status is not "published";
    # absent in ledger = unpublished; entries = selection.publishable(...)
def held_back(entries, ledger) -> list[ChronicleEntry]: ...
    # unpublished entries before the last published one (MC-29)
```

Rules:

1. Entries are published in chronicle order only (BL-6, BL-13). `next_entry` never looks past an unpublished entry that comes after the last published one.
2. The next entry is due when `effective_origin + publish_after <= now`. Otherwise the run waits for the next OS-scheduled invocation (CLI-7).
3. There is no skip state (BL-12). A late entry is published when found due; its lateness is not added to `time_adjustment` (BL-30).
4. `is_missed`: due before `now - catch_up_after`. A missed entry waits until `catch_up_spacing` has passed since `last_published_at` (`catch_up_wait`), unless nothing is published yet (BL-32).

Worked example: origin 08:00, entries every 5 minutes, Blogger off from 08:00 to 09:00, `catch_up_after: 30m`, `catch_up_spacing: 10m`. At 09:00 the entries due before 08:30 are missed: the first is published at 09:00, the next at 09:10, and so on; entries due later than 08:30 are published on time once they are reached. `time_adjustment` is only changed by `--shift-missed`.

### 6.4 Retry and failure handling (`blogger/runner.py`)

`publish_with_retry(publisher, text)`:

- Calls `publisher.publish(text)`.
- If the result is `ok`, returns it.
- If `result.permanent`, returns it immediately. No retry in the same run (BL-15). The entry is `failed`.
- Otherwise (transient: network, rate limit, 5xx), retries up to 3 attempts in total, waiting 5 s before the second attempt and 15 s before the third. The sleep function is injected, so tests pass a no-op (T-5).
- Each error is logged at ERROR level with its code and a redacted message (BL-14, ERR-6).

After a failed entry, the run stops (BL-17). The ledger records the failure with `status: failed`, `last_error`, and `error_permanent` set from `PublishResult.permanent`.

Retry rule for a later run, checked before anything is posted:

- `failed` with `error_permanent: false` (transient): the entry is retried first, as an ordinary entry.
- `failed` with `error_permanent: true`: the run posts nothing, logs the entry, the stored error and the path of the ledger file that must be reset, and exits 1. Nothing else is published, so the order is kept (BL-15, §7.4). `mb-blog` never asks a question here, because it may run from a scheduler with nobody at the console.
- To retry a permanent failure, the operator fixes the cause (content or configuration), then sets that entry's `status` back to `unpublished` in `publication-ledger.yaml`. The next run clears `error_permanent` when the entry is published. `scripts/publish_until_done.py` offers to do this reset at start (`LedgerFile.clear_failure`).

The run that records a failure also logs the ledger path: for a permanent failure it says that the entry must be reset there; for a transient one, that the next run retries it first.

Exit code 1 is returned when the run ends with any `failed` entry (ERR-4).

### 6.5 Dry run (`--dry-run`, `publishing/dry_run.py`)

The dry run is accelerated (BL-31). It ignores the timeline.

Flow:

```text
config    = load ProjectConfig                  (BL-1; no origin or credentials required)
chronicle = load Chronicle                      (BL-2; full validation, as in a normal run)
ledger    = load if present; never created      (story_id check applies if present)
for entry in chronicle order (all entries, regardless of ledger status):
    DryRunPublisher.preview(entry.id, entry.text)  (logs the would-be post; no waiting, no backoff)
report summary; exit 0 (exit 1 on any validation error)
```

- `DryRunPublisher.preview(entry_id, line)` logs `DRY RUN would publish <entry_id>: <line>`; the line is `runner.dry_run_line`: character, kind, target and rendered text, for example `jim reply to e-0001: Della (@handle), …` (MC-31). Missing handles show as `<HANDLE_ENV>`. It writes to the console and to `blogger.log`, and returns a successful `PublishResult` with `post_id=None`. The dry-run loop calls `preview`, which has the entry id. The other methods exist only to satisfy the Publisher protocol.
- The purpose is validation: the operator sees every post, in order, and confirms the files are valid, without waiting for the schedule.
- The dry run writes nothing: no ledger changes (including `time_adjustment`), no platform calls, and no ledger file created.
- `dry_run: true` in `project.yaml` runs this same mode (§14).

Tests use `FakePublisher` or `DryRunPublisher`. They never construct `BlueskyPublisher` with real credentials (T-4, T-7).

### 6.6 Ledger (`blogger/ledger.py`)

Implemented as the class `LedgerFile` (path plus model). Operations: `load`, `load_or_create`, `get(entry_id)` (absent → `unpublished`), `mark_published(...)`, `mark_failed(...)`, `mark_deleted(entry_id, at)`, `undeleted_post_ids()` (entries with a post ID and no `deleted_at`), `add_time_adjustment(shift)` (used only by `--shift-missed`; a negative shift is refused), `save()`, and `reset()`. `needs_deletion(entry)` is the test behind `undeleted_post_ids()`. `mark_*` add the attempts of the current call to the stored count. `mark_published` clears `last_error` and `error_permanent`.

```python
def reset(ledger: Ledger) -> Ledger:
    # every entry -> status unpublished, published_at None, platform_post_id None,
    # attempts 0, last_error None; time_adjustment 0s; entries are kept, not deleted
```

`--reset-ledger --yes` loads the ledger (with the story-id check), resets it, saves it, and exits 0. The chronicle and source document are not read or modified (BL-28). Without `--yes`, the command exits 2 before touching any file (acceptance criterion 6).

### 6.7 Connectivity test (`--testconn`)

- Loads only `project.yaml`. Does not require `chronicle.yaml` (CLI-4).
- Checks one account at a time (characters that share an account are tested once).
- Checks that the credential env vars are set. Missing ones are reported by name, and the command exits 1 (BL-25 allows this mode to run without credentials, but it must report them).
- Calls `publisher.healthcheck()`. The Bluesky adapter logs in and fetches the account profile. It does not post.
- Prints diagnostic lines with timestamps: service URL, handle (not the password), request type, status, and redacted response summary. Passwords, tokens, and app passwords are never printed (BL-26).
- Does not write the ledger and does not change any file (CLI-4).

---

