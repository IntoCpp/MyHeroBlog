# publishing

The publisher interface and the platform adapters. The Blogger depends only on the interface, not on any platform. Bluesky is the only adapter in Phase 1.

Full design: [design.md](../../../design.md) §7. This readme is the summary for the folder.

## Modules

| Module | Responsibility |
| --- | --- |
| `base.py` | `PublishResult` (ok, post id, error code and message, `permanent` flag), `HealthResult` (ok and redacted detail lines), and the `Publisher` protocol: `publish(text)` and `healthcheck()`. |
| `dry_run.py` | `DryRunPublisher`: logs each would-be post as `DRY RUN would publish <entry_id>: <text>`. It makes no platform call. |
| `bluesky.py` | Phase 4: the Bluesky adapter. Logs in, sends posts, maps platform errors to `permanent` or transient. It does no scheduling and no ledger work. |
| `factory.py` | Phase 4: `make_publisher(config, env)`. Refuses any platform other than `bluesky`. |

## Rules

- Nothing in `blogger/` imports a platform library. Adapters are the only place where platform libraries are used.
- An adapter reports an error as a `PublishResult`. It does not raise for publish failures, so the runner can apply the retry rules.
- `permanent=True` means a retry cannot help (rejected content, bad credentials). Transient errors (network, rate limit, 5xx) leave it `False`.

## Status

Phase 3: `base.py` and `dry_run.py` are complete and tested. Phase 4: `bluesky.py` (the only module that imports `atproto`) and `factory.py` are complete. The error mapping is recorded in `design.md` §14 item 7. Tests use a fake client, so no test reaches the network.
