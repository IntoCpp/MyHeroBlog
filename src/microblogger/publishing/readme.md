# publishing

The publisher interface and the platform adapters. The Blogger depends only on the interface, not on any platform. Bluesky is the only adapter in Phase 1.

This readme is the summary for the folder. The design details are in the section at the end of this file, and the root README's Design section links here.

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

Phase 3: `base.py` and `dry_run.py` are complete and tested. Phase 4: `bluesky.py` (the only module that imports `atproto`) and `factory.py` are complete. The error mapping is recorded in the root README's Design section (§14, item 7). Tests use a fake client, so no test reaches the network.

---

## Design details (moved from design.md in Phase 5)

### 7. Publishing interface

### 7.1 Protocol (`publishing/base.py`)

```python
@dataclass(frozen=True)
class PublishResult:
    ok: bool
    post_id: str | None
    error_code: str | None
    error_message: str | None
    permanent: bool = False

@dataclass(frozen=True)
class HealthResult:
    ok: bool
    details: list[str]        # redacted lines for --testconn

class Publisher(Protocol):
    def publish(self, text: str) -> PublishResult: ...
    def healthcheck(self) -> HealthResult: ...
```

The core runner depends only on these types (BL-9, BL-18, BL-19). Nothing in `blogger/` imports `atproto`.

### 7.2 Bluesky adapter (`publishing/bluesky.py`)

`BlueskyPublisher(handle, app_password, service_url)`:

- Login: creates the atproto client and logs in once per run (session/auth, BL-20). The session is kept in memory only.
- `publish(text)`: sends a post with `client.send_post(text=...)`. Returns the post URI as `post_id`.
- Error translation: the mapping of atproto errors to `permanent` is finalised in Phase 3 (§14). The intended categories are: authentication failures and rejected or too-long content are permanent; network errors, rate limits, and 5xx responses are transient (BL-14, BL-15).
- The adapter does not decide scheduling, catch-up, or ledger updates (BL-21).

### 7.3 Factory (`publishing/factory.py`)

```python
def make_publisher(config: ProjectConfig, env: Mapping[str, str]) -> Publisher:
    if config.platform != "bluesky":
        raise ConfigError(f"Unsupported platform '{config.platform}'; Phase 1 supports only 'bluesky'.")
    handle = env_required(config.account.handle_env)
    password = env_required(config.account.app_password_env)
    return BlueskyPublisher(handle, password, config.account.service_url)
```

Config validation already rejects other platforms (BL-10). The factory check is a second line of defence with a clear message.

---

