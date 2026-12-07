# Micro Blogger

## 1. Project Overview

Micro Blogger is a Python application that automatically publishes short blog posts on social media platforms.

Posts describe events from a predefined story, written from the perspective of one or more characters.

**Example:** D'Artagnan, from *The Three Musketeers*, publishes daily posts describing his adventures as the story unfolds. Depending on the events, he may publish more than once a day.

The stories and their associated posts are defined or generated in advance. The application publishes them according to a predefined schedule.

The initial objective is to experiment with automated storytelling through microblogging platforms and observe how audiences interact with the characters and their stories.

## User Manual

### Story Generator: `mb-generate`

`mb-generate` builds the Story Chronicle (`chronicle.yaml`) for one project folder. The project folder holds `generation-request.yaml` **must be fill by you** and the source document it names. See `test_data/the_gift_of_the_magi/` for an example.

Usage, run from the project folder that contains `pyproject.toml`:

```powershell
uv run mb-generate test_data\the_gift_of_the_magi
uv run mb-generate test_data\the_gift_of_the_magi -v
uv run mb-generate --help
```

| Argument | Meaning |
| --- | --- |
| `PROJECT_DIR` | The project folder. Required. |
| `-v`, `--verbose` | Also show debug details (input sizes, prompt names) in the console and in `generator.log`. |
| `-h`, `--help` | Show the usage and stop. |

What a run does:

- Reads `generation-request.yaml` and the source document.
- For each of the three stages, uses its cache file if one exists (`cache-chapter-analysis.yaml`, `cache-story-planning.yaml`, `cache-blog-generation.yaml`). Otherwise it calls the AI model and saves the result to the cache file.
- Checks the chronicle. If a check fails, nothing is written and the old `chronicle.yaml` is kept.
- Writes `chronicle.yaml` last. Progress and errors go to the console and to `generator.log`.

To regenerate one stage, delete its cache file and run again. Stages whose cache files are still present are not repeated.

AI calls need the `OPENAI_API_KEY` variable, set in the environment or in `.env` in the project folder. Without it, a run stops before any call. A run in which all three cache files already exist needs no key and makes no AI call.

> **Cost caution:** a run that makes AI calls costs money. Run it only after the prompts in [`prompts/`](prompts/readme.md) have been reviewed. A second run with the cache files present makes no AI calls.
>
> **Not yet available:** web research (`allow_research: true` in `generation-request.yaml`). The run refuses it with a message. Set it to `false`.

Exit codes: `0` success; `1` an error (the reason is in the console and in `generator.log`); `2` bad arguments.

### Blogger: `mb-blog`

`mb-blog` publishes the entries of `chronicle.yaml` that are due. It records every outcome in `publication-ledger.yaml`, so an entry that was published is never posted again. It reads `project.yaml` for the platform, the start time (`publishing.origin`), and the dry-run setting.

```powershell
uv run mb-blog test_data\the_gift_of_the_magi --dry-run
uv run mb-blog test_data\the_gift_of_the_magi
uv run mb-blog test_data\the_gift_of_the_magi --delete-posts --yes
uv run mb-blog test_data\the_gift_of_the_magi --reset-ledger --yes
uv run mb-blog test_data\the_gift_of_the_magi -v
uv run mb-blog --help
```

| Command | What it does |
| --- | --- |
| `mb-blog PROJECT_DIR` | Publishes the entries that are due now, in order. Stops at the first failure. If nothing is due, it says so and exits 0. If `dry_run: true` is set in `project.yaml`, it behaves as `--dry-run`. |
| `--dry-run` | Lists every post in order, without waiting. Publishes nothing and writes nothing. The ledger is not created. |
| `--delete-posts --yes` | Deletes from Bluesky every post recorded in the ledger, in order, and records each deletion in `publication-ledger.yaml` (`deleted_at`). The entries stay `published`, so a publish run does not post them again. It stops at a rate-limit error and exits 1; run it again the next day to continue, because the service counts each deletion as a third of a post. Refused for a `dry_run: true` project. Without `--yes` it refuses and exits 2. |
| `--reset-ledger --yes` | Sets every entry back to unpublished and the time adjustment to `0s`. The chronicle is not changed. Refused (exit 1) while any post is still on Bluesky; run `--delete-posts --yes` first. Without `--yes` the command refuses and exits 2. |
| `-v`, `--verbose` | Adds debug lines to the console and to `blogger.log`. |
| `--testconn` | Checks the account. It logs in and reads the profile, and posts nothing. It needs `project.yaml` and the credentials, not the chronicle. It prints the service, the handle, and the result, never the password. If a credential variable is missing, it names it and exits 1. Setup: [`bluesky_how.md`](bluesky_how.md). |

Notes:

- A publish run needs `publishing.origin` in `project.yaml`. A dry run does not.
- Each late post moves the schedule. Later posts keep their spacing from the time the previous post actually went out, and no burst of overdue posts goes out in one run.
- Transient errors are retried after 5 s and 15 s. A permanent error is not retried. It is recorded in the ledger, and later runs stop at that entry. To retry it, fix the cause, then set that entry's `status` back to `unpublished` in `publication-ledger.yaml`.
- A publish run to Bluesky needs the two credential variables named in `project.yaml` (by default `BLUESKY_HANDLE` and `BLUESKY_APP_PASSWORD`), set in the environment or in `.env`. If one is missing, the run names it and stops before anything is posted.
- Exit codes: `0` success, nothing due, or dry run; `1` an error or a failed entry; `2` bad arguments.

### Real-life test: publish until done

Use this to test a project on a live service. The script runs `mb-blog` again and again, waiting between runs, until every entry is posted. It is in [`scripts/`](scripts/readme.md).

> **This posts to the live service.** It publishes real posts. Set `publishing.dry_run: false` in `project.yaml`, set the credentials, and use a test account.

```powershell
uv run python scripts/publish_until_done.py test_data\the_gift_of_the_magi
uv run python scripts/publish_until_done.py test_data\the_gift_of_the_magi --interval 300
uv run python scripts/publish_until_done.py --help
```

| Argument | Meaning |
| --- | --- |
| `PROJECT_DIR` | The project folder. Required. |
| `--interval SECONDS` | Wait between runs. Default 60. |

- It stops with exit `0` when every entry is published.
- It stops with exit `1` when an entry fails permanently, or when a run cannot start, for example because the credentials are missing. The message says why. Nothing is posted in that case.
- It refuses to start when `dry_run: true` is set.
- Stop it at any time with Ctrl+C. Published entries stay in the ledger, and running it again continues from the next unpublished entry.

## Developer

Design: see the [Design section](#8-design) below, which links to the readme of each folder. Test strategy: [tests/readme.md](tests/readme.md).

### Dry run for developers

The dry run is the quickest check that a chronicle is valid and reads in order. It needs no account and waits for nothing:

```powershell
uv run mb-blog test_data\the_gift_of_the_magi --dry-run
```

The output lines `DRY RUN would publish e-0001: ...` show what a real run would post. The same lines are written to `blogger.log` in the project folder.

### Running the tests

Run these commands from the project folder (the one that contains `pyproject.toml`).

First time only, install the dependencies:

```powershell
uv sync
```

Run the full test suite:

```powershell
uv run pytest
```

Useful variations:

| Goal | Command |
| --- | --- |
| Show each test name | `uv run pytest -v` |
| Run one test file | `uv run pytest tests/common/test_models.py` |
| Run one folder | `uv run pytest tests/blogger` |
| Run one test by name | `uv run pytest tests/blogger/test_runner.py::test_transient_failure_after_three_attempts_stops_the_run` |
| Run tests whose name matches a word | `uv run pytest -k epub` |
| Stop at the first failure | `uv run pytest -x` |

A passing run ends with a line such as `215 passed` (the number grows as tests are added). The tests never post to Bluesky and never call OpenAI, so they need no account, no API key, and no `.env` file.

### Code quality check

`ruff` checks the code in `src/` for style problems, unused imports, import order, and common bug patterns. Its settings are in `pyproject.toml` (`[tool.ruff]`). Run it from the project folder:

```powershell
uv run ruff check
```

A clean run prints `All checks passed!`. Many findings can be fixed automatically with `uv run ruff check --fix`.

### Secrets check

`tests/test_secrets.py` scans the committed text files for password-shaped and API-key-shaped values, checks that `project.yaml` files hold only variable names, and checks that `.gitignore` covers `.env` and `*.log`. Run only this check with:

```powershell
uv run pytest tests/test_secrets.py
```

### Project folders

| Folder | Purpose |
| --- | --- |
| [src/microblogger/](src/microblogger/readme.md) | The Python package behind both utilities. |
| [tests/](tests/readme.md) | Automated tests, run with pytest. |
| [test_data/](test_data/readme.md) | Sample source documents and project folders for the tests. |
| [scripts/](scripts/readme.md) | Helper scripts for the operator, such as the real-life publish test. |

## 2. Development Approach

This project is developed with the assistance of AI agents throughout the development process.

Development follows these steps:

1. **Project description:** Establish and maintain a clear project vision and scope.
2. **Requirements:** Define functional and non-functional requirements.
3. **Design:** Establish the software architecture and technical design.
4. **Work plan:** Break implementation into manageable tasks.
5. **Implementation:** Execute the work plan, using AI agents as development assistants.

Each phase should produce documented artifacts that can be used by subsequent phases.

Requirements and design decisions should be documented before implementation. Avoid introducing unnecessary complexity or making architectural decisions prematurely.

## 3. Phase 1 — Proof of Concept

The first phase focuses on publishing a single character's story through Bluesky.

### Scope and constraints

- Only one character is supported.
- The character has one manually created Bluesky account.
- Account credentials and publishing configuration are provided through project configuration.
- Story content and publishing timestamps are generated in advance.
- Publishing is automatic, based on the predefined schedule.
- Python is the primary development language.
- The publishing service must be abstracted so that other platforms can be supported in the future.

Multi-character stories, multiple accounts and social interactions are explicitly outside the scope of Phase 1.

## 4. Main Components

The application consists of two independent command-line utilities:

- **Story Generator** — uses an AI agent (OpenAI Agent SDK) to analyze a source document and produce the character's posts with a relative publishing schedule (the *Story Chronicle*).
- **Blogger** — reads the Story Chronicle and publishes due entries on the configured platform (Bluesky in Phase 1), tracking what has been published.

Longer term, the Story Generator may also build a story from a user-supplied description and web research (for example: *"Create blog entries for the Apollo 13 crew, covering the period from the morning of the launch until their return to Earth."*). Phase 1 always works from a dedicated source document, such as a public-domain book from [Project Gutenberg](https://www.gutenberg.org/).

## 5. Requirements

The Phase 1 requirements are specified in [`requirements.md`](requirements.md). It is the reference for:

- Functional requirements of the Story Generator and the Blogger.
- Official artifact names and the project-folder layout.
- Data and configuration contracts (Generation Request, Story Chronicle, Project Configuration, Publication Ledger, generator cache files).
- Scheduling, missed posts, retries, duplicate prevention and error handling.
- Credentials handling, command-line interface, logging and testing.

When this README and `requirements.md` disagree on Phase 1 details, `requirements.md` applies.

## 6. Technical Guidelines

- **Language:** Python.
- **AI integration:** OpenAI Agent SDK.
- **Initial publishing platform:** Bluesky.
- **Publishing architecture:** Platform-independent interface with service-specific implementations.
- **Development process:** Requirements and design first, implementation afterward.

Keep the implementation simple and proportional to the proof-of-concept requirements.

Avoid unnecessary abstractions, dependencies and infrastructure. Future functionality should not complicate Phase 1 unless a small design decision can prevent substantial rework later.

## 7. Future Possibilities

The following ideas are outside the scope of Phase 1. They are recorded as potential future enhancements and should not influence the initial implementation unless explicitly approved.

### 7.1. Multiple Characters

### 7.1.1. Multiple Characters on the same Account

Support multiple characters, using the same account. Each characters would pre-post the text with their respective identity. 

Example: (account "Adventure to the north pole") 
- (Post-1) Joe: It's cold outside.
- (Post-2) Marcel: I saw a fish.

### 7.1.2 Multiple Characters and Accounts

Support multiple characters, each with an independent social media identity.

Potentially support several characters within the same story, as well as multiple stories running simultaneously.

Investigate [Micro.blog](https://micro.blog/), which supports multiple blogs under a single account.

### 7.2. Character Interaction

Maintain a character profile containing background information, personality, knowledge and relevant story context.

Use this information to allow an AI agent to interact with users who respond to the character's posts.

Potential functionality includes:

- Replying to comments and mentions.
- Maintaining character consistency during conversations.
- Ensuring responses respect the character's knowledge and the story's chronology.
- Distinguishing between information known by the character and information known by the reader.

### 7.3. Additional Publishing Platforms

Support additional microblogging services beyond Bluesky.

Potential candidates include:

- Threads.
- Tumblr.
- Mastodon.
- Micro.blog.

### 7.4. Audience and Story Analytics

Explore ways to measure audience engagement and understand how readers interact with the stories.

Potential metrics include followers, likes, replies, reposts and overall story engagement.

---


## 8. Design

This section is the design overview for the whole project. Detailed design for each folder is in that folder's readme, listed in the table below. The section numbers (§) used in `requirements.md` and `work-plan.md` refer to the former design document; the same text is now in this section and in the folder readmes.

| Folder | Design details |
| --- | --- |
| `src/microblogger/common/` | [Shared components](src/microblogger/common/readme.md) |
| `src/microblogger/generator/` | [Story Generator](src/microblogger/generator/readme.md) |
| `src/microblogger/blogger/` | [Blogger](src/microblogger/blogger/readme.md) |
| `src/microblogger/publishing/` | [Publishing interface](src/microblogger/publishing/readme.md) |
| `tests/` | [Testing design](tests/readme.md) |


**Status:** Revision 2 (after operator review). Input: `requirements.md` (revision 3). Requirement IDs (SG-, BL-, CLI-, ERR-, T-, NFR-) refer to that file.

---

### 1. Overview and principles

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

### 2. Technology choices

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
| Linting | **ruff** | Development only. Checks `src/`; settings in `pyproject.toml`. |

Dependencies: openai-agents, atproto, pydantic, pyyaml, ebooklib, python-dotenv. Dev: pytest, ruff. Nothing else (NFR-2).

---

### 3. Repository layout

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

### 8. Data flow

The diagram is in [design-data-flow.svg](design-data-flow.svg), next to this file:

![Micro Blogger Phase 1 data flow](design-data-flow.svg)

Summary:

- The Generator reads the Generation Request and the Source Document (`.txt` or `.epub`), runs stages 1–3, saves each stage's cache file, validates, and writes `chronicle.yaml` last.
- The operator may hand-edit `chronicle.yaml`.
- The Blogger reads `project.yaml`, `chronicle.yaml`, and `publication-ledger.yaml`, publishes the next due entry through the publisher, and saves the ledger after each entry.
- The dry run uses the same inputs but skips the timeline, the platform, and all writes.

Cache files are read only by the Generator. The Blogger ignores them (requirements §7.5).

---

### 9. Error handling summary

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

### 10. Secrets

- Credentials are environment variables only (BL-24). The YAML holds the env var **names** (`BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD`), not the values.
- `ProjectConfig` loading never logs the values. The `RedactingFilter` masks the values of the configured env vars in every log record.
- `--testconn` prints only the handle and redacted summaries.
- `.gitignore` covers `*.log`, `.env`, `secrets.*`, and any local secrets file. `test_data/` contains only fixture YAML and source files with no credentials (BL-22, BL-23, acceptance 9).
- The OpenAI API key is read from the environment by the Agents SDK. The Generator never prints it.

---

### 13. Requirements traceability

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

### 14. Open decisions and assumptions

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
9. **Web search tool.** Deferred (operator: OK). The pipeline refuses `allow_research: true` until web research is built. When it is added, the hosted web-search tool of openai-agents is used, and its name is confirmed then.

Assumptions added in revision 2 (not yet confirmed by the operator):

10. **Dry-run scope.** The dry run does not require `publishing.origin` or credentials, and it lists every chronicle entry regardless of ledger status, since nothing is published.
11. **Time adjustment without threshold.** Every late publish adds its full lateness to `time_adjustment`, including a few seconds of normal delay between runs.
12. **EPUB library.** `ebooklib` is used for EPUB reading (operator choice). Automated tests use a small generated EPUB, not the full book.

---

### 15. Out of scope for this design

Per requirements §2.2: multiple characters or accounts, other platforms, live replies, analytics, generation at publish time, a web UI, a scheduler process, a built-in wait loop, and a "brief only" mode. None of these appear in the design.

## 9. Instructions for AI Agents

AI agents contributing to this project must follow these guidelines:

1. Treat this README as the primary description of the project vision and current scope, and `requirements.md` as the specification of Phase 1.
2. Respect the Phase 1 constraints. Do not implement future features without explicit authorization.
3. Do not assume unresolved design decisions have already been made.
4. When a decision is required, explain the alternatives and their implications before committing to an approach.
5. Keep requirements, design documents and implementation consistent with one another.
6. Prefer simple, maintainable solutions over unnecessary abstractions.
7. Update the documentation when approved decisions change the project scope, architecture or behavior.
8. Do not begin implementation of a component until its requirements and design have been established and approved.

**Immediate development objective:** Phase 5 is code-complete. Next: the operator reviews the three prompt drafts in `prompts/`, then runs the manual acceptance checks in `work-plan.md` section 8.
