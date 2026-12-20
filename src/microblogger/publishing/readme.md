# publishing

The publisher interface and the platform adapters. The Blogger depends only on the interface, not on any platform. Bluesky is the only adapter in Phase 1.

This readme is the summary for the folder. The design details are in the section at the end of this file, and the root README's Design section links here.

## Modules

| Module | Responsibility |
| --- | --- |
| `base.py` | Result types (`PublishResult` with post id and CID, `HealthResult`, `PostListResult`, `RecordListResult`, `LookupResult`), references (`PostRef`, `ReplyTo`, `AccountRecord`), and the `Publisher` protocol (§7.1). |
| `dry_run.py` | `DryRunPublisher`: logs each would-be entry as `DRY RUN would publish <entry_id>: <line>`, where the line names the character, the kind, the target and the rendered text. It makes no platform call. |
| `bluesky.py` | The Bluesky adapter. Logs in once per run, sends posts (with reply, quote and mention links), likes, reposts, follows and unfollows, lists and deletes records, maps platform errors to `permanent` or transient. It does no scheduling and no ledger work. |
| `factory.py` | `make_publisher(platform, character, env)`: the publisher of one character's account. Refuses any platform other than `bluesky`; `missing_message` names missing variables. |

## Rules

- Nothing in `blogger/` imports a platform library. Adapters are the only place where platform libraries are used.
- An adapter reports an error as a `PublishResult`. It does not raise for publish failures, so the runner can apply the retry rules.
- `permanent=True` means a retry cannot help (rejected content, bad credentials). Transient errors (network, rate limit, 5xx) leave it `False`.

## Status

Phase 3: `base.py` and `dry_run.py` are complete and tested. Phase 4: `bluesky.py` (the only module that imports `atproto`) and `factory.py` are complete. The error mapping is recorded in the root README's Design section (§14, item 7). Revision 4 added the reactions, records and per-character factory (design §16.5). Unit tests use a fake client, so they do not reach the network; the opt-in live test (`tests/live/`, `pytest -m live`) checks the real service with the two test accounts.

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

@dataclass(frozen=True)
class PostRef:              # what a reply, quote, like or repost needs
    uri: str
    cid: str

class Publisher(Protocol):
    def publish(self, text, reply_to: ReplyTo | None = None, quote: PostRef | None = None,
                mentions: Sequence[str] = ()) -> PublishResult: ...
    def like(self, target: PostRef) -> PublishResult: ...
    def repost(self, target: PostRef) -> PublishResult: ...
    def follow(self, handle: str) -> PublishResult: ...
    def unfollow(self, handle: str) -> PublishResult: ...
    def delete_post(self, post_id: str) -> PublishResult: ...
    def delete_record(self, uri: str) -> PublishResult: ...  # like, repost, follow or post
    def list_post_ids(self) -> PostListResult: ...
    def list_records(self, kind: RecordKind) -> RecordListResult: ...  # like, repost, follow
    def resolve_handle(self, handle: str) -> LookupResult: ...  # handle -> account id (DID)
    def healthcheck(self) -> HealthResult: ...
```

`PublishResult` carries `post_id` (the record's AT URI) and `cid`. `mentions` lists handles that appear in the text as `@handle`; the adapter turns each into a link.

The core runner depends only on these types (BL-9, BL-18, BL-19). Nothing in `blogger/` imports `atproto`.

### 7.2 Bluesky adapter (`publishing/bluesky.py`)

`BlueskyPublisher(handle, app_password, service_url)`:

- Login: creates the atproto client and logs in once per run (session/auth, BL-20). The session is kept in memory only.
- `publish(text, reply_to, quote, mentions)`: `client.send_post` with a reply reference (root and parent), a record embed for a quote, and mention facets. Facet offsets are UTF-8 byte offsets. Returns the post URI and CID.
- `like`, `repost`, `follow` (resolves the handle to a DID once per run), `unfollow` (deletes every follow record of that DID).
- `list_records(kind)` pages through `com.atproto.repo.list_records`; `delete_record(uri)` picks the delete call from the record's collection.
- Error translation: the mapping of atproto errors to `permanent` is finalised in Phase 3 (§14). The intended categories are: authentication failures and rejected or too-long content are permanent; network errors, rate limits, and 5xx responses are transient (BL-14, BL-15).
- The adapter does not decide scheduling, catch-up, or ledger updates (BL-21).

### 7.3 Factory (`publishing/factory.py`)

```python
def make_publisher(platform: str, character: CharacterConfig, env: Mapping[str, str],
                   client_factory=None) -> Publisher:
    # refuses a platform other than bluesky, and names missing variables
    return BlueskyPublisher(env[character.handle_env], env[character.app_password_env],
                            character.service_url, client_factory)
```

One publisher per account: characters that share an account (SS, SM) share one publisher (`blogger/accounts.py`).

Config validation already rejects other platforms (BL-10). The factory check is a second line of defence with a clear message.

---

