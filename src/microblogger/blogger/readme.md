# blogger

The Blogger, the `mb-blog` command. It reads the Story Chronicle and publishes the entries that are due, through the publisher interface. It records each outcome in the publication ledger, so that no entry is posted twice.

Full design: [design.md](../../../design.md) §6. This readme is the summary for the folder.

## Modules

| Module | Responsibility |
| --- | --- |
| `cli.py` | Command line (`mb-blog`): modes `publish`, `--dry-run`, `--reset-ledger --yes`, and `--testconn`. Checks argument rules, loads `.env`, sets up logging, maps errors to exit codes. |
| `config.py` | Loads `project.yaml`. `require_origin` is checked only for a publish run, because a dry run does not need a start time. `require_credentials` names any missing variable (publish run and `--testconn`). |
| `ledger.py` | `LedgerFile`: loads, creates, and saves `publication-ledger.yaml`. Gives each entry's state (unpublished when absent), records outcomes, adds lateness to the time adjustment, and resets. Refuses a ledger for another story. |
| `scheduler.py` | Pure functions: `effective_origin`, `due_time`, `next_entry`. No I/O. |
| `runner.py` | `run_publish` (the publish loop), `publish_with_retry` (3 attempts, waits of 5 s and 15 s, injected sleep), and `run_dry` (lists every entry in order). |

## How they interact

```text
cli.main
  -> _publish (normal)
       config.load_project_config -> config.require_origin
       publisher is None? -> ConfigError (no adapter until Phase 4)
       ledger.LedgerFile.load_or_create
       runner.run_publish(chronicle, ledger, origin, platform, publisher)
            loop:
              scheduler.next_entry            (first entry not published; chronicle order)
              permanent failure on record?    -> exit 1, nothing posted
              scheduler.due_time(effective_origin)
              not due yet?                    -> exit 0 (CLI-7)
              runner.publish_with_retry       -> publisher.publish(text)
              ok:     mark_published, add_time_adjustment(lateness), save; continue
              failed: mark_failed, save; exit 1 (BL-17)
  -> _publish (dry run)
       runner.run_dry -> DryRunPublisher.preview for every entry; no waiting, no writes
  -> _reset
       ledger.LedgerFile.load (story check) -> reset -> save
```

The runner takes its clock (`now`) and its sleep function as parameters, so tests run without waiting. The publisher is injected too. Nothing in this folder imports a platform library (BL-18, BL-19).

## Behaviour

- **No burst (BL-30).** Each publish adds its lateness to the time adjustment, and the next entry is checked again against the new effective origin. One run never posts entries the schedule has not reached.
- **Order and no skipping (BL-6, BL-12).** Entries are posted in chronicle order. A failed entry is retried before anything after it.
- **Retry (BL-14, BL-15).** Transient failures are retried up to 3 times in the same run. Permanent failures are not retried. A permanent failure is stored with `error_permanent: true`, and later runs stop at that entry until the operator fixes the cause and sets its status back to `unpublished`.
- **Saves after each outcome (BL-7).** A crash loses at most the post in flight.
- **Dry run.** Uses the same chronicle checks, lists every entry, and writes nothing. It does not create a ledger.
- **Reset (BL-27 to BL-29).** Needs `--yes`. Sets every entry to `unpublished` and the time adjustment to `0s`. The chronicle is read only to check the story id, and it is never changed.

## Status

Phase 3 (fake publisher) is complete. Phase 4 adds the Bluesky publisher (through `publishing/factory.py`), the credential check before a publish run (BL-25), and a real `--testconn` (login and profile read, no post). The one live check, `--testconn` against a real test account, is run by the operator (see `bluesky_how.md` section 6).
