# Micro Blogger — Software Design (Phase 1)

**Status:** Revision 2 (after operator review). Input: `requirements.md` (revision 3). Requirement IDs (SG-, BL-, CLI-, ERR-, T-, NFR-) refer to that file.

---

## 1. Overview and principles

Micro Blogger is two independent command-line utilities that share one small Python package:

- **Story Generator** (`mb-generate`): reads a Generation Request and a Source Document (plain text or EPUB), runs three AI stages, and writes `chronicle.yaml`.
- **Blogger** (`mb-blog`): reads `project.yaml`, `chronicle.yaml`, and `publication-ledger.yaml`, publishes entries through a publisher interface, and updates the ledger.

The **Story Chronicle** is the only data contract between the two utilities. Neither utility imports the other's logic.

Data flow diagram: [design-data-flow.svg](design-data-flow.svg)

![Micro Blogger Phase 1 data flow](design-data-flow.svg)

Design principles, taken from NFR-10 and G-4:

1. **Proportional.** One package, two CLIs, one publisher interface with one adapter. No plugin system, no database, no queue, no web framework.
2. **Deterministic core, AI at the edge.** The Blogger contains no AI code. The Generator's AI calls are isolated behind one function. Everything that can be checked in code (schema, offsets, lengths, ids) is checked in code, not left to the model.
3. **Pure scheduling.** Due-time logic is a set of pure functions that take `now` as an argument. Tests never sleep and never read the wall clock (T-5).
4. **Write early, write atomically.** The ledger is written after each successful publish. Chronicle, cache, and ledger files are written through a temp file plus `os.replace` so a crash never leaves a half-written file (ERR-3, ERR-5).
5. **Fail fast and loudly.** Invalid input stops the run before any side effect. Every error goes to the console and to the utility's log file (ERR-6).

---

## 2. Technology choices

| Concern | Choice | Notes |
| --- | --- | --- |
| Language | Python 3.12 | Current maintained 3.x release at the time of writing (NFR-1). |
| Env and dependencies | **uv** (`pyproject.toml`, `uv.lock`) | NFR-11. |
| Schema validation | **pydantic v2** | Models for all five file types, unknown fields ignored (`extra="ignore"`). Gives field-level error messages for ERR-1. |
| YAML | **PyYAML** (`yaml.safe_load` / `safe_dump`) | Comments are written by hand in the operator's files. The tool never round-trips comments (see §14). |
| AI agent | **openai-agents** (OpenAI Agents SDK) | SG-20. Used for stage calls with structured output. |
| EPUB reading | **ebooklib** | Used only in `common/source.py` to extract text from EPUB files (§5.5). |
| Bluesky | **atproto** Python client | Used only inside `publishing/bluesky.py`. |
| Logging | stdlib `logging` | NFR-8. |
| CLI | stdlib `argparse` | CLI-1. |
| Tests | **pytest** | T-1. |

Dependencies: openai-agents, atproto, pydantic, pyyaml, ebooklib, python-dotenv. Dev: pytest. Nothing else (NFR-2).

---

## 3. Repository layout

```text
pyproject.toml
uv.lock
.gitignore                       # *.log, .env, secrets files (see §10)
design-data-flow.svg             # diagram linked from §1 and §8
prompts/
  chapter_analysis.md            # stage 1 prompt (SG-24)
  story_planning.md              # stage 2 prompt
  blog_generation.md             # stage 3 prompt
src/microblogger/
  __init__.py
  common/
    models.py                    # pydantic models for the 5 file types
    durations.py                 # "0s", "12h", "1d" <-> timedelta
    files.py                     # safe YAML load/save, atomic write, path resolution
    source.py                    # source reader: .txt as UTF-8, .epub via ebooklib (§5.5)
    logging_setup.py             # console + file handler, log_verbose, redaction filter
    env.py                       # loads the local .env file; shell variables win (§10); secret values for masking
    clock.py                     # utc_now(), the one place the clock is read (tests pass a fixed clock)
    errors.py                    # exception hierarchy and exit codes
  generator/
    cli.py                       # argparse + main()
    pipeline.py                  # orchestrates request -> stages -> chronicle
    stages.py                    # stage definitions: prompt file, model, payload model
    cache.py                     # load/validate/write cache-*.yaml
    agent_runner.py              # the single place that calls the OpenAI Agents SDK
    validation.py                # post-generation checks (§5.6)
  blogger/
    cli.py                       # argparse + main(); publish / dry-run / testconn / reset dispatch
    config.py                    # project.yaml loading and origin check (credential checks in Phase 4)
    scheduler.py                 # pure due-time and next-entry functions
    ledger.py                    # LedgerFile: load/create/save, get, mark_*, add_time_adjustment, reset
    runner.py                    # publish run: loop, retry, stop-on-failure
  publishing/
    base.py                      # Publisher protocol, PublishResult, HealthResult
    bluesky.py                   # BlueskyPublisher adapter
    dry_run.py                   # DryRunPublisher (logs the would-be posts, posts nothing)
    factory.py                   # make_publisher(config): bluesky only (BL-10)
tests/
  conftest.py                    # project-folder copy fixture, FakePublisher, FakeStageRunner, clock
  common/ generator/ blogger/ publishing/
test_data/the_gift_of_the_magi/  # fixture project (requirements §4)
test_data/the three musketeers/  # EPUB source for manual runs
```

Entry points in `pyproject.toml`:

- `mb-generate = "microblogger.generator.cli:main"`
- `mb-blog = "microblogger.blogger.cli:main"`

Both are also runnable as `python -m microblogger.generator` and `python -m microblogger.blogger`.

The prompt directory is found relative to the installed package root or through a setting. Prompt paths are resolved in one place (`generator/stages.py`), so moving the prompt files only requires one change (SG-24).

---

## 4. Shared components

### 4.1 Data models (`common/models.py`)

One pydantic model per contract. Each model sets `schema_version: Literal[1]` and `extra="ignore"`.

| Model | File | Key validation (requirements ref.) |
| --- | --- | --- |
| `GenerationRequest` | `generation-request.yaml` | `story.id` URL-safe; `source.document_path` required, extension `.txt` or `.epub`; at least one of `frequency` / `max_posts_per_calendar_day`; `models` values non-empty if present; `allow_research` defaults false (§7.1). |
| `Chronicle` | `chronicle.yaml` | `entry_id` unique; `text` non-empty and ≤ `max_post_length` when present; first `publish_after` is zero; offsets non-decreasing in file order (§7.2). |
| `ProjectConfig` | `project.yaml` | `platform == "bluesky"`; `publishing.origin` optional at load time, required by a normal publish run; `dry_run` default false (§7.3, BL-10). |
| `Ledger` | `publication-ledger.yaml` | `story_id` string; `time_adjustment` duration (default `0s`); entries keyed by `entry_id`; status enum `unpublished`, `published`, `failed` (§7.4). Each entry has `attempts`, `last_error`, and `error_permanent` (true when the last failure cannot be fixed by a retry; §6.4). |
| `CacheFile` | `cache-*.yaml` | `stage` enum; `model`, `parameters` (settings used for the AI call), `generated_at`; `payload` validated against the stage's payload model (§5.3). |

Durations: a `Duration` type parses `"0s"`, `"12h"`, `"1d"`, `"48h"` into `timedelta`.

Timestamps: stored as ISO 8601 with `Z` (UTC). Parsed with timezone; a naive timestamp is rejected with a field-level error.

### 4.2 File helpers (`common/files.py`)

- `load_yaml(path, model)`: reads UTF-8, parses YAML, validates with the model. Raises `FileMissingError` (ERR-2) or `ValidationError` (ERR-1). Each message names the file, the field path, and the problem.
- `save_yaml_atomic(path, data)`: writes to `path.with_suffix(".tmp")`, flushes, then `os.replace`. Used for chronicle, ledger, and cache.
- `resolve_project_paths(project_dir)`: returns a small dataclass with all standard paths (§4 of requirements). The utilities take only the folder and use this helper (CLI-2).

Atomic write on Windows: `os.replace` is atomic on the same volume and works on Windows. If the target is locked by an editor, the error is reported and nothing is deleted (ERR-5).

### 4.3 Logging (`common/logging_setup.py`)

- `setup_logging(project_dir, log_name, verbose)` configures the root logger for one run:
  - Console handler: INFO, or DEBUG when `-v` is given.
  - File handler appending to `generator.log` or `blogger.log` in the project folder (UTF-8). It also accepts DEBUG only when `-v` is given.
  - A `RedactingFilter` that masks any value from environment variables named in `ProjectConfig` (app password, tokens) and common secret patterns (BL-26).
- `log_verbose(text)`: the only way verbose debug lines are emitted. It logs at DEBUG level. Because both handlers accept DEBUG only with `-v`, it writes to the console and to the log file only when verbose is on (CLI-3). Raw `print` is not used for debug output.
- Errors are logged at ERROR level so they always reach the console and the file (NFR-8, ERR-6). The console handler is always at least WARNING.

### 4.4 Errors and exit codes (`common/errors.py`)

| Exception | Raised when | Exit code |
| --- | --- | --- |
| `ConfigError` | invalid or missing `project.yaml`, unknown platform, missing origin (normal run), missing credentials (normal run) | 1 |
| `FileMissingError` | a required file does not exist (ERR-2) | 1 |
| `ValidationError` | a file fails schema or rule checks (ERR-1) | 1 |
| `GenerationError` | AI provider failure, cache invalid, post-generation check failed (ERR-3) | 1 |
| `LedgerMismatchError` | ledger `story_id` ≠ chronicle `story.id` | 1 |
| `PublishError` | a publish run ended with unresolved `failed` entries (ERR-4) | 1 |

Argparse usage errors (including `--reset-ledger` without `--yes`, CLI-5) exit with code 2, which is argparse's default.

Each `main()` catches the exception hierarchy, logs the message, and returns the exit code. Unexpected exceptions are logged with a traceback and exit 1. Success exits 0, including the "too early, nothing to do" case (CLI-7).

---

## 5. Story Generator

### 5.1 CLI

```text
mb-generate PROJECT_DIR [-v]
```

- `PROJECT_DIR` (required, positional): the project folder (CLI-2).
- `-v` / `--verbose`: enables verbose output (CLI-3).
- `--help` describes every option (CLI-1).

No other options. Per-stage models come from the request file, not from the command line (§7.1).

### 5.2 Pipeline

```text
load + validate generation-request.yaml          (SG-1)
read source document (.txt or .epub)             (SG-2, §5.5)
for stage in [chapter_analysis, story_planning, blog_generation]:
    if cache-<stage>.yaml exists:
        load and validate it -> payload           (SG-26; invalid -> GenerationError, no overwrite)
        log "cache hit"
    else:
        build stage input (request + source + previous payload)
        payload = agent_runner.run_stage(stage, input, model)   # single AI call
        save cache-<stage>.yaml atomically                       (SG-25)
        log "cache miss, AI call made"
entries = build chronicle entries from stage 3 payload
validation.check(chronicle)                      (§5.6)
save chronicle.yaml atomically                   (SG-10, SG-11, ERR-3)
```

The chronicle is written only after all stages and all checks succeed. A failure at any stage leaves the chronicle untouched (ERR-3). Cache files written by earlier successful stages are kept, so a re-run can resume from the failed stage.

### 5.3 Stages (`generator/stages.py`)

Each stage is a small record:

```python
@dataclass(frozen=True)
class StageSpec:
    name: str            # "chapter_analysis" | "story_planning" | "blog_generation"
    prompt_path: Path    # prompts/<name>.md
    payload_model: type  # pydantic model for the stage output
    model_key: str       # key under generation.models
    default_model: str = "gpt-4o"
```

Payload models (pydantic, the "AI return" schema, also used as the agent's `output_type`):

- **ChapterAnalysis**: list of chapters, each with significant events (ordered), characters, locations, and relationships; plus a `running_summary` string. Stored so later runs skip the AI call (SG-19).
- **StoryPlan**: list of `planned_posts`, each with `slot_index`, `publish_after` (duration), `event_refs` (ids from ChapterAnalysis), and `in_story_time`; plus `shortfall_notes` (SG-9, SG-15).
- **BlogGeneration**: list of `entries`, each with `entry_id`, `publish_after`, `text`, `in_story_time`, and `notes`; plus `generator_notes` (the body of `generator:` in the chronicle).

These models are the cache payload schema. A cache file is valid only if its payload validates against the stage's model (SG-26).

### 5.4 Agent runner (`generator/agent_runner.py`)

The only module that imports the OpenAI Agents SDK.

```python
@dataclass(frozen=True)
class StageResult:
    payload: BaseModel            # validated against spec.payload_model
    model: str                    # model actually used (logged, cached)
    parameters: dict[str, Any]    # settings used for the call (logged, cached; SG-12, §7.5)

class StageRunner(Protocol):
    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult: ...
```

- Phase 2 status: `UnavailableRunner` is the default for `mb-generate`. It raises `GenerationError` ("needs an AI call ... added in Phase 5"). Stages with a valid cache file run without it.
- Real implementation `OpenAIStageRunner` (Phase 5): builds an `Agent(name=..., model=model, instructions=prompt_text, output_type=spec.payload_model, tools=tools)` and runs it with `Runner.run_sync` (or the async equivalent wrapped in `asyncio.run`).
- `tools`: chosen inside the runner, not passed in. Empty unless `generation.allow_research` is true. Then the web search tool is added (SG-22). The research flag and the warning in the request file are the only switch. The exact tool name is finalised in Phase 5 (§14).
- Provider errors (auth, rate limit, network, timeout) are caught and re-raised as `GenerationError` with a readable message, and no secrets are included (NFR-5, SG-8 logging rule).
- Tests inject a `FakeStageRunner` that returns canned payloads and counts calls. The cache-hit test asserts the call count is zero (T-6, T-7).

API key and base URL come from the environment (SG-21). They are never read from or written to YAML.

### 5.5 Source reader and stage 1 chunking (`common/source.py`)

`read_source(path) -> str`:

- `.txt`: the file read as UTF-8.
- `.epub`: `ebooklib` opens the package and the text of its document items is taken in spine (reading) order. Markup is removed with the standard library HTML parser. The result is plain text. No extracted copy is written to the project folder.
- Any other extension is rejected before reading (ERR-1, §7.1).

Stage 1 processes the extracted text chapter by chapter. Chapter boundaries are found by a simple regex on heading lines (for example `^(CHAPTER|Chapter)\b` or a Roman numeral line). If no chapter markers are found, the whole text is one chunk. The stage-1 prompt receives the current `running_summary` with each chunk. One AI call covers the whole stage, so the chunk loop is internal to the call.

Stage 1 is one agent call in Phase 1. Chunking within the prompt keeps the call count, and therefore cost, predictable.

### 5.6 Post-generation validation (`generator/validation.py`)

Deterministic checks run on the assembled chronicle before the write. Any failure raises `GenerationError` naming the entry and the rule (ERR-3):

- `entry_id` values are unique.
- `text` is non-empty and its length is at most `max_post_length` (default 300, SG-5).
- The first `publish_after` is zero; offsets are non-decreasing in order (SG-7, SG-8).
- `entries` may be empty. An empty list is valid, and the generator logs a warning (§7.2).
- `story.id` and `character_name` are copied from the request, not from the AI output.

Checks the model does not perform reliably (for example the exact count of posts per calendar day) are checked in code only where the rule is precise. Otherwise they are recorded as warnings in `generator.notes`. `allowed_hours` is a soft hint only (§14).

### 5.7 Chronicle output

`chronicle_builder.py` builds the `Chronicle` model from the request metadata and the stage-3 payload. It sets `generated_at` to the current UTC time, copies `content.language` and `max_post_length`, and sets `generator.notes`. The Blogger ignores `notes`, `in_story_time`, and `generator` (§7.2).

---

## 6. Blogger

### 6.1 CLI

```text
mb-blog PROJECT_DIR [-v] [--dry-run | --testconn | --reset-ledger --yes]
```

| Option | Meaning |
| --- | --- |
| `PROJECT_DIR` | project folder (CLI-2) |
| `-v`, `--verbose` | verbose output (CLI-3) |
| `--dry-run` | accelerated dry run: no timeline, no waiting, nothing published or written; the would-be posts are shown (BL-31, CLI-8) |
| `--testconn` | check credentials and connectivity; no chronicle needed; no ledger change (CLI-4) |
| `--reset-ledger` | restore every ledger entry to `unpublished` and `time_adjustment` to `0s` (BL-27) |
| `--yes` | required with `--reset-ledger` (BL-29, CLI-5) |

Modes:

- Default (no flag): publish run.
- `--dry-run`, `--testconn`, and `--reset-ledger` are mutually exclusive. Implemented with an argparse mutually exclusive group over those three options.
- `--reset-ledger` without `--yes`: parser error, exit 2, message: "--reset-ledger requires --yes".
- `--yes` alone: parser error ("--yes is only valid with --reset-ledger").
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
    result = publish_with_retry(publisher, entry.text)                     (§6.4)
    if result.ok:
        published_at = utc_now()
        ledger.mark_published(entry.id, post_id, published_at)
        ledger.add_time_adjustment(published_at - entry_due)               (BL-30)
        ledger.save()                                                      (BL-7)
    else:
        ledger.mark_failed(entry.id, error)
        ledger.save()
        break                                                              (BL-17)
report summary; exit 1 if any entry is failed                              (ERR-4)
```

The loop re-checks due time before each publish, using the time adjustment written by the previous publish in the same run. One run therefore never publishes a burst of entries the schedule has not yet reached (BL-30). Entries are never skipped (BL-12).

The ledger is saved after each entry, so a crash loses at most the in-flight post. The "duplicate after crash" case is accepted (BL-16, decision 15).

### 6.3 Scheduler (`blogger/scheduler.py`)

Pure functions, no I/O:

```python
def due_time(effective_origin: datetime, entry: ChronicleEntry) -> datetime: ...
def next_entry(chronicle: Chronicle, ledger: LedgerFile) -> ChronicleEntry | None: ...
    # first entry in chronicle order whose status is not "published"; absent in ledger = unpublished
```

Rules:

1. Entries are published in chronicle order only (BL-6, BL-13). `next_entry` never looks past an unpublished entry.
2. The next entry is due when `effective_origin + publish_after <= now`. Otherwise the run waits for the next OS-scheduled invocation (CLI-7).
3. There is no skip state. A late entry is published as soon as the run finds it due, and its lateness is added to `time_adjustment` (BL-12, BL-30).

Time adjustment worked example: origin 08:00, entries at `0s` and `12h`. Run at 08:00:12 publishes entry 1. Lateness is 12 s, so `time_adjustment` becomes `12s`. Entry 2 is due at 20:00:12, which keeps the 12-hour spacing from the actual post. If the Blogger was off for three days, entry 1 is published at the first run, and entry 2 is due 12 hours after that post, not immediately.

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
- `failed` with `error_permanent: true`: the run posts nothing, logs the entry and the stored error, and exits 1. Nothing else is published, so the order is kept (BL-15, §7.4).
- To retry a permanent failure, the operator fixes the cause (content or configuration), then sets that entry's `status` back to `unpublished` in `publication-ledger.yaml`. The next run clears `error_permanent` when the entry is published.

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

- `DryRunPublisher.preview(entry_id, text)` logs `DRY RUN would publish <entry_id>: <text>` to the console and to `blogger.log`, and returns a successful `PublishResult` with `post_id=None`. The dry-run loop calls `preview`, which has the entry id. `publish(text)` exists only to satisfy the Publisher protocol.
- The purpose is validation: the operator sees every post, in order, and confirms the files are valid, without waiting for the schedule.
- The dry run writes nothing: no ledger changes (including `time_adjustment`), no platform calls, and no ledger file created.
- `dry_run: true` in `project.yaml` runs this same mode (§14).

Tests use `FakePublisher` or `DryRunPublisher`. They never construct `BlueskyPublisher` with real credentials (T-4, T-7).

### 6.6 Ledger (`blogger/ledger.py`)

Implemented as the class `LedgerFile` (path plus model). Operations: `load`, `load_or_create`, `get(entry_id)` (absent → `unpublished`), `mark_published(...)`, `mark_failed(...)`, `add_time_adjustment(delta)` (negative lateness is refused), `save()`, and `reset()`. `mark_*` add the attempts of the current call to the stored count. `mark_published` clears `last_error` and `error_permanent`.

```python
def reset(ledger: Ledger) -> Ledger:
    # every entry -> status unpublished, published_at None, platform_post_id None,
    # attempts 0, last_error None; time_adjustment 0s; entries are kept, not deleted
```

`--reset-ledger --yes` loads the ledger (with the story-id check), resets it, saves it, and exits 0. The chronicle and source document are not read or modified (BL-28). Without `--yes`, the command exits 2 before touching any file (acceptance criterion 6).

### 6.7 Connectivity test (`--testconn`)

- Loads only `project.yaml`. Does not require `chronicle.yaml` (CLI-4).
- Checks that the credential env vars are set. Missing ones are reported by name, and the command exits 1 (BL-25 allows this mode to run without credentials, but it must report them).
- Calls `publisher.healthcheck()`. The Bluesky adapter logs in and fetches the account profile. It does not post.
- Prints diagnostic lines with timestamps: service URL, handle (not the password), request type, status, and redacted response summary. Passwords, tokens, and app passwords are never printed (BL-26).
- Does not write the ledger and does not change any file (CLI-4).

---

## 7. Publishing interface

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

## 8. Data flow

The diagram is in [design-data-flow.svg](design-data-flow.svg), next to this file:

![Micro Blogger Phase 1 data flow](design-data-flow.svg)

Summary:

- The Generator reads the Generation Request and the Source Document (`.txt` or `.epub`), runs stages 1–3, saves each stage's cache file, validates, and writes `chronicle.yaml` last.
- The operator may hand-edit `chronicle.yaml`.
- The Blogger reads `project.yaml`, `chronicle.yaml`, and `publication-ledger.yaml`, publishes the next due entry through the publisher, and saves the ledger after each entry.
- The dry run uses the same inputs but skips the timeline, the platform, and all writes.

Cache files are read only by the Generator. The Blogger ignores them (requirements §7.5).

---

## 9. Error handling summary

| Req. | Situation | Behaviour |
| --- | --- | --- |
| ERR-1 | Invalid YAML, rule violation, or unsupported source extension | Exit 1. Message: file, field path, problem. Console + log. |
| ERR-2 | Missing required file | Exit 1. Message includes path. Console + log. |
| ERR-3 | AI failure or post-check failure | Exit 1. No chronicle write. Earlier stage caches kept. |
| ERR-4 | Publish run ends with `failed` entries | Exit 1. |
| ERR-5 | Any failure | No file deleted. Atomic writes leave the previous file intact. |
| ERR-6 | Any error | Console and utility log file. |
| BL-12 | Overdue entry | Never skipped. Published in order; lateness goes to `time_adjustment` (BL-30). |
| BL-14 | Transient publish failure | Up to 3 attempts per run (waits 5 s, 15 s), then `failed`; retried on a later run. |
| BL-15 | Permanent publish failure | `failed` with reason; not retried in the same run; not retried on later runs until the content or config changes. |
| BL-17 | Any failed publish | Run stops; later entries untouched. |
| BL-25 | Missing credentials on a normal publish run | Exit 1 before any post. `--testconn` reports them. |
| BL-31 | Dry run | Accelerated; logs would-be posts; exit 0 unless validation fails. Writes nothing. |
| Invalid cache (SG-26) | Cache exists but fails validation | `GenerationError` naming the cache file. Operator deletes it to rerun. |

---

## 10. Secrets

- Credentials are environment variables only (BL-24). The YAML holds the env var **names** (`BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD`), not the values.
- `ProjectConfig` loading never logs the values. The `RedactingFilter` masks the values of the configured env vars in every log record.
- `--testconn` prints only the handle and redacted summaries.
- `.gitignore` covers `*.log`, `.env`, `secrets.*`, and any local secrets file. `test_data/` contains only fixture YAML and source files with no credentials (BL-22, BL-23, acceptance 9).
- The OpenAI API key is read from the environment by the Agents SDK. The Generator never prints it.

---

## 11. Testing design

Principles: pytest only (T-1), no live services (T-7), no posting (T-4), no real waits (T-5).

Fixtures (`tests/conftest.py`):

- `project_dir(tmp_path)`: copies `test_data/the_gift_of_the_magi/` into `tmp_path` so tests never modify the fixture.
- `epub_source(tmp_path)`: builds a small EPUB in the test (a few chapters, no copyrighted text), so EPUB tests stay fast.
- `fake_publisher`: records calls, returns scripted results (ok, transient failure, permanent failure).
- `fake_stage_runner`: returns canned stage payloads and counts calls.
- `clock`: a controllable `now` provider, and a `no_sleep` backoff function.
- `env`: a dict with fake `BLUESKY_HANDLE` / `BLUESKY_APP_PASSWORD` values.

Required test coverage (T-6) mapped to modules:

| Requirement (T-6) | Test module |
| --- | --- |
| Generate, produce valid chronicle | `tests/generator/test_pipeline.py` (fake stage runner) |
| EPUB and TXT source reading; unsupported extension rejected | `tests/common/test_source.py` (generated EPUB) |
| Validate files (schema and rules) | `tests/common/test_models.py` |
| Schedule and offset computation | `tests/blogger/test_scheduler.py` |
| Duration parsing | `tests/common/test_durations.py` |
| Dry-run (`--dry-run`): accelerated, all entries listed, writes nothing | `tests/blogger/test_runner.py` |
| `--testconn` without a chronicle | `tests/blogger/test_blog_cli.py` |
| `--reset-ledger --yes` resets all states and `time_adjustment` | `tests/blogger/test_ledger.py`, `test_blog_cli.py` |
| Refuse reset without `--yes` (exit 2, ledger unchanged) | `tests/blogger/test_blog_cli.py` |
| Ledger duplicate skip (`published` not re-posted) | `tests/blogger/test_runner.py` |
| Catch-up and time adjustment (BL-30): spacing kept, no burst in one run | `tests/blogger/test_scheduler.py`, `test_runner.py` |
| Early exit when nothing due (exit 0, no post) | `tests/blogger/test_runner.py` |
| Stop after first failure; retry transient up to 3 | `tests/blogger/test_runner.py` |
| Permanent failure not retried in same run | `tests/blogger/test_runner.py` |
| Story-id mismatch refused | `tests/blogger/test_ledger.py`, `test_blog_cli.py` |
| Cache hit skips AI call (call count 0) | `tests/generator/test_cache.py` |
| Invalid cache fails clearly, file kept | `tests/generator/test_cache.py` |
| Post-check failure writes no chronicle | `tests/generator/test_validation.py` |
| argparse options, `--help`, `-v`, `--dry-run` exclusivity | `tests/blogger/test_blog_cli.py`, `tests/generator/test_cli.py` |
| Secrets redacted | `tests/common/test_logging.py` |
| Adapter error translation (fake atproto client) | `tests/publishing/test_bluesky.py` |

Not tested (to avoid trivial tests): plain getters or setters, and dataclass construction.

Test count is not a goal. The table above is the minimum.

---

## 12. Implementation phases

Each phase ends with a green `pytest` run (T-3). The next phase does not start while tests fail.

| Phase | Scope | Exit criteria |
| --- | --- | --- |
| 0 | Scaffold: `uv init`, `pyproject.toml`, package skeleton, `.gitignore`, pytest config. Create the folder `readme.md` files per the `project-documentation` rule as each folder is created. | `uv run pytest` runs (no tests yet is acceptable) |
| 1 | `common/`: models, durations, file helpers, source reader (TXT, EPUB), logging, errors | Validation, source, and atomic-write tests pass |
| 2 | Blogger core with `FakePublisher`: config (no credentials check yet), scheduler, ledger, runner (time adjustment), CLI (publish, `--dry-run`, reset, testconn stub) | All BL behaviours that don't need Bluesky pass; acceptance 4, 5, 6, 8 covered |
| 3 | `publishing/bluesky.py`, factory, `--testconn` real path, credential checks, permanent-error mapping (§14) | Adapter tests with fake client pass; `--testconn` tests pass |
| 4 | Generator: request loading, cache, stage runner interface with fake, pipeline, validation, chronicle writer, CLI | Acceptance 1 covered with fake stages; cache-hit and invalid-cache tests pass |
| 5 | Real `OpenAIStageRunner`, prompt files, web search tool (§14), manual smoke test on the sample project and the EPUB (operator-run, not in CI). At the end of the coding phase, replace this design document with a "Design" section in `README.md` (`project-documentation` rule). | Manual run produces a chronicle; the Blogger `--dry-run` on it prints the plan |

Phases 2 and 3 can be swapped if Bluesky credentials are not ready. Phase 5 needs live API access and is operator-run.

---

## 13. Requirements traceability

| Requirement group | Design section |
| --- | --- |
| Official names and artifacts (§4) | 3, 4.2 |
| Story Generator inputs and stages (SG-1–SG-3, SG-20–SG-24) | 5.1–5.5 |
| EPUB source format (§5.3, SG-2, §7.1) | 4.1, 5.5 |
| Post content, length, offsets, order (SG-4–SG-9, SG-13–SG-17) | 5.3, 5.5, 5.6 |
| Chronicle output (SG-10, SG-11, ERR-3) | 5.2, 5.7 |
| Generator logging (SG-12, NFR-8) | 4.3 |
| Cache (SG-25, SG-26, SG-19, §7.5) | 5.2, 5.3, 11 |
| Character and research safety (SG-18, SG-22) | 5.4, 5.6 |
| Blogger inputs and validation (BL-1–BL-3) | 6.2, 4.1 |
| Publish rules and order (BL-4–BL-8, BL-13) | 6.2, 6.3 |
| Late entries and time adjustment (BL-11, BL-12, BL-30) | 6.2, 6.3, 4.1 |
| Publisher interface (BL-9, BL-18–BL-21, BL-10) | 7 |
| Retry and failure (BL-14–BL-17) | 6.4 |
| Credentials (BL-22–BL-26) | 10, 6.7 |
| Ledger reset (BL-27–BL-29) | 6.6, 6.1 |
| Accelerated dry run (BL-31, CLI-8, NFR-9) | 6.1, 6.5 |
| Schemas (§7.1–7.5) | 4.1 |
| CLI (CLI-1–CLI-8) | 5.1, 6.1, 6.2, 6.7, 4.3 |
| Error handling (ERR-1–ERR-6) | 4.4, 9 |
| NFR-1–NFR-11 | 2, 4.3, 6.2, 10 |
| Testing (T-1–T-7) | 11, 12 |

---

## 14. Open decisions and assumptions

Status of each item after review.

1. **Pydantic v2.** Decided (operator: yes).
2. **PyYAML.** Decided (operator: OK). The tool never rewrites operator-edited files. It writes only the ledger, cache, and chronicle from scratch.
3. **`allowed_hours` as a soft hint.** Decided (operator: OK). The Generator passes `allowed_hours` and `timezone` to the stage-2 prompt only. The post-check does not enforce them.
4. **Stage 1 chunking.** Decided (operator: OK). Simple heading regex, single-chunk fallback, running summary carried in the prompt.
5. **Late entries.** Closed. Entries are never skipped. Lateness is applied as a time adjustment stored in the ledger (BL-30, §6.2, §6.3).
6. **Dry-run skip marks.** Closed. The dry run writes nothing at all (BL-31).
7. **Permanent error classification.** Decided in Phase 4 from the installed client (atproto 0.0.75, `atproto_client/request.py` and `exceptions.py`). Implemented in `publishing/bluesky.py` (`translate_error`):

   | atproto error (HTTP status) | Class | `error_code` | `permanent` |
   | --- | --- | --- | --- |
   | `InvokeTimeoutError`, `NetworkError` (also 409, 413, 502), `httpx.TransportError` | transport | `network` | false |
   | `RateLimitExceededError` (429) | rate limit | `rate_limited` | false |
   | `RequestException` with status 5xx | server | `server` | false |
   | `UnauthorizedError` (401, 403), `LoginRequiredError` | auth | `auth` | true |
   | `BadRequestError` (400) | rejected request or content | `rejected` | true |
   | `RequestException` with other status | rejected | `rejected` | true |
   | anything else | unknown | `unexpected` | true |

   Unknown errors are permanent on purpose: the run stops and the operator looks, instead of retrying without end. Known limit: an expired access token would return 400, which is treated as rejected. The client has session-refresh code (a `_refresh_lock` in `atproto_client/client.py`), but I have not confirmed that it covers this case. Check it in the first real run.
8. **Backoff.** Decided (operator: 5 s, then 15 s). Three attempts per run; the waits are constants in `runner.py`.
9. **Web search tool.** Deferred to Phase 5 (operator: OK). The openai-agents hosted web-search tool is used when `allow_research` is true. Confirm the tool name then.

Assumptions added in revision 2 (not yet confirmed by the operator):

10. **Dry-run scope.** The dry run does not require `publishing.origin` or credentials, and it lists every chronicle entry regardless of ledger status, since nothing is published.
11. **Time adjustment without threshold.** Every late publish adds its full lateness to `time_adjustment`, including a few seconds of normal delay between runs.
12. **EPUB library.** `ebooklib` is used for EPUB reading (operator choice). Automated tests use a small generated EPUB, not the full book.

---

## 15. Out of scope for this design

Per requirements §2.2: multiple characters or accounts, other platforms, live replies, analytics, generation at publish time, a web UI, a scheduler process, a built-in wait loop, and a "brief only" mode. None of these appear in the design.
