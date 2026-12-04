# common

Code shared by both utilities: the file contracts, file I/O, durations, the source reader, logging, `.env` loading, and the error types.

| Module | Purpose |
| --- | --- |
| `errors.py` | Exception types. Each one maps to exit code 1; argparse errors use 2. |
| `durations.py` | Parses `0s`, `12h`, `1d` and other duration strings; formats them back. |
| `models.py` | Pydantic models for the Generation Request, Story Chronicle, Project Configuration, Publication Ledger, and generator cache files. Rule checks from requirements §7 live here. |
| `files.py` | `load_yaml` (validates and names the field on error), `save_yaml_atomic` (temp file plus replace), `resolve_project_paths`. |
| `source.py` | `read_source`: plain text (UTF-8) or EPUB (reading order, markup removed). |
| `logging_setup.py` | `setup_logging` (console and file), `log_verbose` (debug lines, shown only with `-v`), and the redaction filter. |
| `env.py` | `load_dotenv_file`: loads `.env`; variables already in the environment win. |

Tests for this package are in `tests/common/`.

Phase 1 status: complete, with 75 tests passing (Phase 0 smoke test included).
