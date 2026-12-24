# common

Code shared by both utilities: the file contracts, the project loader, mention placeholders, file I/O, durations, the source reader, logging, `.env` loading, the clock, and the error types.

| Module | Purpose |
| --- | --- |
| `errors.py` | Exception types. Each one maps to exit code 1; argparse errors use 2. |
| `durations.py` | Parses `0s`, `12h`, `1d` and other duration strings; formats them back. |
| `models.py` | Pydantic models for the Project Configuration (with the characters), Story Chronicle, Publication Ledger, generator cache, progress, and usage files. Rule checks from requirements §7 and §15 live here. Revision 5: `CharacterConfig.enabled` with `ProjectConfig.enabled_only()` (a copy without the disabled characters), `publishing.catch_up_after` / `catch_up_spacing`, `content.language: source`, `Chronicle.suggested_check_interval`, and the price file models `ModelPrice` / `PriceFile`. |
| `project.py` | `load_project`: the one reader of `project.yaml`, used by every tool. `parse_project(text)` does the same checks on text (used by the comment-keeping writer). Refuses the revision-3 format with a hint, then checks the rules that span the file (`check_project`: unique ids over every character, story mode against the enabled characters). `missing_credentials`: the account variables that are not set. |
| `mentions.py` | The `@{id}` placeholder pattern and helpers: the ids a text mentions, replace placeholders, keep only allowed ones. |
| `files.py` | `load_yaml` (validates and names the field on error), `save_yaml_atomic` (temp file plus replace), `resolve_project_paths`, and the lower-level `read_text`, `parse_yaml`, `validate_data`, `write_text_atomic` (keeps the newlines it is given). |
| `project_writer.py` | `save_project(path, changes)`: changes `project.yaml` and keeps its comments, quoting, key order and line endings (ruamel.yaml round trip, design §18.5). The result is checked with `parse_project` before the atomic write; `REMOVE` deletes a key. `render_project` returns the text that would be written. |
| `lock.py` | `ProjectLock`: the project lock `.microblogger.lock` (JSON: process id, time taken), created with `O_EXCL`. A lock whose process is gone, or older than the last boot, is stale and taken over. Used by `blogger/step.py` and the GUI (design §18.9). |
| `source.py` | `read_source`: plain text (UTF-8) or EPUB (reading order, markup removed). |
| `logging_setup.py` | `setup_logging` (console and file), `close_logging`, `log_verbose` (debug lines, shown only with `-v`), and the redaction filter. |
| `env.py` | `load_dotenv_file`: loads `.env`; variables already in the environment win. `secret_values`: values of secret-like variables, for log masking. |
| `clock.py` | `utc_now`: the only place that reads the clock for the utilities. Tests pass a fixed clock instead. |

Tests for this package are in `tests/common/`.

Status: Phase 1 complete. `clock.py` and `secret_values` were added in Phase 3 so that both utilities share them. Revision 4 (multi-character blogging) merged the Generation Request into `ProjectConfig` and added `project.py` and `mentions.py` (design §16). Revision 5 added `project_writer.py`, `lock.py`, disabled characters, the catch-up settings and the price file models (design §18).

---

## Design details (moved from design.md in Phase 5)

### 4. Shared components

### 4.1 Data models (`common/models.py`)

One pydantic model per contract. Each model sets `extra="ignore"`. `ProjectConfig` and `Chronicle` use `schema_version: Literal[2]` (revision 4); the other files stay at 1.

| Model | File | Key validation (requirements ref.) |
| --- | --- | --- |
| `ProjectConfig` | `project.yaml` | Everything the Generation Request held (§7.1: `story.id` URL-safe; `source.document_path` `.txt` or `.epub`; `frequency` or `max_posts_per_calendar_day`; non-empty `models`, now with `interactions`; `allow_research` false) and the publishing settings (§7.3: `platform == "bluesky"`; `publishing.origin` required by a publish run only; `dry_run`, `verbose`, auto-continue). Revision 4: `story_mode` (`SS`, `SM`, `MM`), `characters` (at least one), `interaction_level` (`low`, `normal`, `high`), `content.link_buffer` (default 50, below `max_post_length`; `generation_length` is the difference). Rules that span the file are in `project.py`. |
| `CharacterConfig` | one entry of `characters` | `id` URL-safe; `handle_env` and `app_password_env` must look like variable names (a value is refused without echoing it); `service_url`; `regenerate` label (any scalar, kept as text); `knows_at_start` (character id → relationship). `account_key()` groups characters that share an account. |
| `Chronicle` | `chronicle.yaml` | `story_mode` and `characters` (id, name); `entry_id` unique; first `publish_after` is zero; offsets non-decreasing in file order (§7.2). Each entry has a `character` (listed in `characters`) and a `kind`: `post`, `reply`, `quote` (with `text`, ≤ `max_post_length`), `like`, `repost` (no text), `follow`, `unfollow` (a `target_character`). `reply`, `quote`, `like`, `repost` name an earlier `target` of another character, which must be a post, reply or quote (MC-20). `regenerated_labels()` reads `generator.regenerated`. |
| `LedgerEntry` | ledger entry | `deleted_at` is set when `--delete-posts` removed the record; the entry stays `published`. `character` and `platform_post_cid` (revision 4): the CID is needed to reply to, quote, like or repost the post. |
| `Ledger` | `publication-ledger.yaml` | `story_id` string; `time_adjustment` duration (default `0s`); entries keyed by `entry_id`; status enum `unpublished`, `published`, `failed` (§7.4). Each entry has `attempts`, `last_error`, and `error_permanent` (true when the last failure cannot be fixed by a retry; §6.4). |
| `CacheFile` | `cache-part-NNN-*.yaml` | `stage` enum; `model`, `parameters` (settings used for the AI call), `generated_at`; `payload` validated against the stage's payload model (§5.3). |
| `GenerationProgress`, `PartRecord`, `RegenerationState` | `generation-progress.yaml` | Source offset, completion, the story so far, who knows and follows whom, the regenerations in progress, and one record per finished part with the state before it (offset base, knowledge, follows, characters), so a part can be made again (generator readme §5.8). |
| `UsageFile`, `UsageRecord` | `generation-usage.yaml` | One record per AI call with the token counts and the estimated cost (generator readme §5.8). |

Durations: a `Duration` type parses `"0s"`, `"12h"`, `"1d"`, `"48h"` into `timedelta`.

Timestamps: stored as ISO 8601 with `Z` (UTC). Parsed with timezone; a naive timestamp is rejected with a field-level error.

### 4.2 File helpers (`common/files.py`)

- `load_yaml(path, model)`: reads UTF-8, parses YAML, validates with the model. Raises `FileMissingError` (ERR-2) or `ValidationError` (ERR-1). Each message names the file, the field path, and the problem.
- `save_yaml_atomic(path, data)`: writes to `path.with_suffix(".tmp")`, flushes, then `os.replace`. Used for chronicle, ledger, and cache.
- `resolve_project_paths(project_dir)`: returns a small dataclass with all standard paths (§4 of requirements). The utilities take only the folder and use this helper (CLI-2).
- `error_location(error, default)` and `error_message(error)`: turn one Pydantic error into the field path and a readable message. Shared by `load_yaml`, the generator cache, and the chronicle validation, so every validation message has the same form.

Atomic write on Windows: `os.replace` is atomic on the same volume and works on Windows. If the target is locked by an editor, the error is reported and nothing is deleted (ERR-5).

### 4.3 Logging (`common/logging_setup.py`)

- `setup_logging(project_dir, log_name, verbose)` configures the root logger for one run:
  - Console handler: INFO, or DEBUG when `-v` is given.
  - File handler appending to `generator.log` or `blogger.log` in the project folder (UTF-8). It also accepts DEBUG only when `-v` is given.
  - A `RedactingFilter` that masks any value from environment variables named in `ProjectConfig` (app password, tokens) and common secret patterns (BL-26).
- `mask_secrets(text, secrets)`: replaces known secret values with `***`. Used by the filter and by the Bluesky adapter for error messages.
- `log_run_start(tool, mode, project_dir, deferred=False)`: the run header. With `deferred=True` (publish runs) the header is held back by a filter on each handler until the first record that is not marked `extra=QUIET`; a run that logs only quiet lines writes one line and no header (MC-32). The filter sits on the handlers, not on the logger, because a logger's filters do not see the records of its child loggers.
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

