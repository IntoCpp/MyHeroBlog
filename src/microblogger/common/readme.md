# common

Code shared by both utilities: the file contracts, file I/O, durations, the source reader, logging, `.env` loading, the clock, and the error types.

| Module | Purpose |
| --- | --- |
| `errors.py` | Exception types. Each one maps to exit code 1; argparse errors use 2. |
| `durations.py` | Parses `0s`, `12h`, `1d` and other duration strings; formats them back. |
| `models.py` | Pydantic models for the Generation Request, Story Chronicle, Project Configuration, Publication Ledger, generator cache, progress, and usage files. Rule checks from requirements §7 live here. |
| `files.py` | `load_yaml` (validates and names the field on error), `save_yaml_atomic` (temp file plus replace), `resolve_project_paths`. |
| `source.py` | `read_source`: plain text (UTF-8) or EPUB (reading order, markup removed). |
| `logging_setup.py` | `setup_logging` (console and file), `log_verbose` (debug lines, shown only with `-v`), and the redaction filter. |
| `env.py` | `load_dotenv_file`: loads `.env`; variables already in the environment win. `secret_values`: values of secret-like variables, for log masking. |
| `clock.py` | `utc_now`: the only place that reads the clock for the utilities. Tests pass a fixed clock instead. |

Tests for this package are in `tests/common/`.

Status: Phase 1 complete. `clock.py` and `secret_values` were added in Phase 3 so that both utilities share them.

---

## Design details (moved from design.md in Phase 5)

### 4. Shared components

### 4.1 Data models (`common/models.py`)

One pydantic model per contract. Each model sets `schema_version: Literal[1]` and `extra="ignore"`.

| Model | File | Key validation (requirements ref.) |
| --- | --- | --- |
| `GenerationRequest` | `generation-request.yaml` | `story.id` URL-safe; `source.document_path` required, extension `.txt` or `.epub`; at least one of `frequency` / `max_posts_per_calendar_day`; `models` values non-empty if present; `allow_research` defaults false (§7.1). |
| `Chronicle` | `chronicle.yaml` | `entry_id` unique; `text` non-empty and ≤ `max_post_length` when present; first `publish_after` is zero; offsets non-decreasing in file order (§7.2). |
| `LedgerEntry` | ledger entry | `deleted_at` is set when `--delete-posts` removed the post; the entry stays `published`. |
| `ProjectConfig` | `project.yaml` | `platform == "bluesky"`; `publishing.origin` optional at load time, required by a normal publish run; `dry_run` default false (§7.3, BL-10); `verbose` default false; `mb-blog` uses it as if `-v` were given. |
| `Ledger` | `publication-ledger.yaml` | `story_id` string; `time_adjustment` duration (default `0s`); entries keyed by `entry_id`; status enum `unpublished`, `published`, `failed` (§7.4). Each entry has `attempts`, `last_error`, and `error_permanent` (true when the last failure cannot be fixed by a retry; §6.4). |
| `CacheFile` | `cache-part-NNN-*.yaml` | `stage` enum; `model`, `parameters` (settings used for the AI call), `generated_at`; `payload` validated against the stage's payload model (§5.3). |
| `GenerationProgress`, `PartRecord` | `generation-progress.yaml` | Source offset, completion, the story so far, and one record per finished part (generator readme §5.8). |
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

