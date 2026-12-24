# Micro Blogger: Design

This is the design overview for the whole project. The detailed design of each code folder is in that folder's readme (see the table below). The user-facing description is in the root [README.md](../README.md), and the specification is [requirements.md](requirements.md).

**Status:** Revision 5 (Project Manager GUI, §17; schedule catch-up and other core changes, §18), approved design; §18 is built (task A2) and §17 is built (task B). Revision 4 (multi-character blogging, §16) is built. Revision 2 was approved by the operator; after the initial development phase it lived in the README's "Design" section. Revision 3 moved it back to this file. Revision 4 adds several characters per story, one configuration file, the interactions stage, and linked interactions between accounts. Requirement IDs (SG-, BL-, MC-, GUI-, CLI-, ERR-, T-, NFR-) refer to `requirements.md`.

**Section numbers.** The § numbers are kept from the original design document, because `requirements.md` and the folder readmes cite them. Sections that are not in this file are in the folder readmes:

| Sections | Topic | Where |
| --- | --- | --- |
| §1–3, §8–10, §13–15 | Overview, technology, layout, data flow, errors, secrets, traceability, decisions | This file |
| §4 | Shared components (models, files, logging, errors) | [src/microblogger/common/readme.md](../src/microblogger/common/readme.md) |
| §5 | Story Generator (CLI, pipeline, stages, agent runner, source reader, validation, chronicle, progress and usage files) | [src/microblogger/generator/readme.md](../src/microblogger/generator/readme.md) |
| §6 | Blogger (CLI, publish run, scheduler, retry, dry run, ledger, connectivity test) | [src/microblogger/blogger/readme.md](../src/microblogger/blogger/readme.md) |
| §7 | Publishing interface and Bluesky adapter | [src/microblogger/publishing/readme.md](../src/microblogger/publishing/readme.md) |
| §11 | Testing design | [tests/readme.md](../tests/readme.md) |
| — | Prompts for the four AI stages | [prompts/readme.md](../prompts/readme.md) |
| §16 | Multi-character blogging (overview; details in the folder readmes) | This file |
| §17 | Project Manager GUI (overview; details in `src/microblogger/gui/readme.md`) | This file |
| §18 | Core changes of revision 5: catch-up, disabled character, language, suggested interval, price file, comment-keeping save, publish step and lock | This file, then the folder readmes when built |

§12 is cited in the traceability table (§13) but is not present in the current documents.

---

## 1. Overview and principles

Micro Blogger is two independent command-line utilities and a local GUI app that share one small Python package:

- **Story Generator** (`mb-generate`): reads `project.yaml` and a Source Document (plain text or EPUB), runs the AI stages on one part of the source (three stages, plus the interactions stage in `MM` mode), and appends the result to `chronicle.yaml`.
- **Blogger** (`mb-blog`): reads `project.yaml`, `chronicle.yaml`, and `publication-ledger.yaml`, publishes entries through a publisher interface (one session per account), and updates the ledger.
- **Project Manager** (`mb-gui`, revision 5, §17): a local browser-based app that lists project folders, shows their status, edits `project.yaml` in forms, and runs the two utilities as subprocesses, including the periodic publish checks. It imports the core for reading; the core never imports it.

The **Story Chronicle** is the only data contract between the two utilities. Neither utility imports the other's logic, with one exception: when `auto_continue: true` is set in `project.yaml`, `mb-blog` calls the generator's `run_generator` to add the next part (see §14, item 13).

Data flow diagram:

![Micro Blogger Phase 1 data flow](design-data-flow.svg)

### Scope and constraints

- One or more characters per story, on one shared account or on one account each (story modes `SS`, `SM`, `MM`; §16). Accounts are created by hand.
- One configuration file per project, `project.yaml`. Account credentials come from the environment; the file holds only the variable names.
- Story content and publishing offsets are generated in advance; publishing follows that schedule automatically.
- Python is the language. The publishing service is behind an interface, so other platforms can be added later.
- Reactions between characters are generated in advance, like posts. Replies to the audience are out of scope (§15).

### Design principles

Taken from NFR-10 and G-4:

1. **Proportional.** One package, two CLIs and one local GUI, one publisher interface with one adapter. No plugin system, no database, no queue. The only web framework is the GUI library of the Project Manager (NiceGUI, served on `127.0.0.1` only; revision 5).
2. **Deterministic core, AI at the edge.** The Blogger contains no AI code. The Generator's AI calls are isolated behind one function. Everything that can be checked in code (schema, offsets, lengths, ids) is checked in code, not left to the model.
3. **Pure scheduling.** Due-time logic is a set of pure functions that take `now` as an argument. Tests never sleep and never read the wall clock (T-5).
4. **Write early, write atomically.** The ledger is written after each successful publish. Chronicle, cache, progress and ledger files are written through a temp file plus `os.replace`, so a crash never leaves a half-written file (ERR-3, ERR-5).
5. **Fail fast and loudly.** Invalid input stops the run before any side effect. Every error goes to the console and to the utility's log file (ERR-6).

### Technical guidelines

- AI integration uses the OpenAI Agents SDK. The first publishing platform is Bluesky.
- Keep the implementation simple and proportional to the requirements. Avoid abstractions, dependencies and infrastructure that the current scope does not need.
- Future functionality should not complicate the current code, unless a small design decision prevents substantial rework later.
- New features follow the same order as the initial work: requirements, then design, then code.

---

## 2. Technology choices

| Concern | Choice | Notes |
| --- | --- | --- |
| Language | Python 3.12 | Current maintained 3.x release at the time of writing (NFR-1). |
| Env and dependencies | **uv** (`pyproject.toml`, `uv.lock`) | NFR-11. |
| Schema validation | **pydantic v2** | Models for all file types, unknown fields ignored (`extra="ignore"`). Gives field-level error messages for ERR-1. |
| YAML | **PyYAML** (`yaml.safe_load` / `safe_dump`) | Comments are written by hand in the operator's files. The CLIs never round-trip comments (see §14). |
| YAML with comments | **ruamel.yaml** (revision 5) | Only for the comment-keeping save of `project.yaml` used by the Project Manager (§18.5) and for reading the template's help texts (§18.10). |
| GUI | **NiceGUI** (revision 5), browser mode | The Project Manager (§17). No pywebview. |
| AI agent | **openai-agents** (OpenAI Agents SDK) | SG-20. Used for stage calls with structured output. |
| EPUB reading | **ebooklib** | Used only in `common/source.py` to extract text from EPUB files (§5.5). |
| Bluesky | **atproto** Python client | Used only inside `publishing/bluesky.py`. |
| Logging | stdlib `logging` | NFR-8. |
| CLI | stdlib `argparse` | CLI-1. |
| Tests | **pytest** | T-1. |
| Linting | **ruff** | Development only. Checks `src/`; settings in `pyproject.toml`. |

Dependencies: openai-agents, atproto, pydantic, pyyaml, ebooklib, python-dotenv; from revision 5 also ruamel.yaml and nicegui (normal dependencies, installed by `uv sync`). Dev: pytest, ruff. Nothing else (NFR-2).

---

## 3. Repository layout

```text
README.md                        # user manual, maintenance, project documents
test-manual-by-operator.md       # manual acceptance runs left to do; deleted when empty
docs/
  readme.md                      # what the documents are; do not edit the template for one project
  design.md                      # this file
  requirements.md                # the specification
  bluesky_how.md                 # how to create the Bluesky account
  design-data-flow.svg           # diagram linked from §1 and §8
  project_template.yaml          # documented project.yaml for new projects (revision 5, §18.10)
ongoing_blog/                    # git-ignored: projects.yaml (GUI state), gui.lock (app lock), prices.yaml (revision 5)
pyproject.toml
uv.lock
.env.example                     # names of the environment variables; copy to .env
.gitignore                       # *.log, .env, secrets files; test_data/ as a whitelist (see §10)
prompts/
  chapter_analysis.md            # stage 1 prompt (SG-24)
  story_planning.md              # stage 2 prompt
  blog_generation.md             # stage 3 prompt
  interactions.md                # stage 4 prompt (MM mode only, MC-13)
src/microblogger/
  common/
    models.py                    # pydantic models for every file type
    project.py                   # load_project: the one reader and checker of project.yaml (MC-4)
    mentions.py                  # @{id} placeholders: find, replace by name or handle
    durations.py                 # "0s", "12h", "1d" <-> timedelta
    files.py                     # safe YAML load/save, atomic write, path resolution
    project_writer.py            # revision 5: comment-keeping save of project.yaml (§18.5)
    lock.py                      # revision 5: project lock .microblogger.lock (§17.3)
    source.py                    # source reader: .txt as UTF-8, .epub via ebooklib (§5.5)
    logging_setup.py             # console + file handler, log_verbose, redaction filter
    env.py                       # loads .env from the working directory; shell variables win (§10)
    clock.py                     # utc_now(), the one place the clock is read
    errors.py                    # exception hierarchy and exit codes
  generator/
    cli.py                       # argparse + main()
    pipeline.py                  # one part per run: project -> stages -> chronicle -> progress
    part_runner.py               # stage inputs, stage-3 posts to drafts, cache or AI call per stage
    batching.py                  # where the next part of the source ends
    stages.py                    # stage definitions: prompt file, model, payload model
    cache.py                     # load/validate/write cache-part-NNN-*.yaml
    agent_runner.py              # the single place that calls the OpenAI Agents SDK
    chronicle_builder.py         # builds a part's entries and merges them into the chronicle
    interactions.py              # stage-4 checks, added likes and follows, reaction timing (code, no AI)
    knowledge.py                 # who knows whom: start values, stage-1 updates, placeholder checks
    regeneration.py              # regenerate one character, part by part (MC-21, MC-22)
    validation.py                # post-generation checks (§5.6)
    usage.py                     # usage log and the cost estimate from ongoing_blog/prices.yaml
    __main__.py                  # python -m microblogger.generator
  blogger/
    cli.py                       # argparse + main(); publish / dry-run / testconn / reset / delete; auto-continue
    config.py                    # origin and credential checks (project.yaml is read by common/project.py)
    accounts.py                  # one publisher per account; character -> publisher
    render.py                    # SM prefix, mentions, overflow (MC-26, MC-27)
    selection.py                 # which entries a run may publish; held-back entries (MC-24, MC-25, MC-29)
    scheduler.py                 # pure due-time and next-entry functions
    ledger.py                    # LedgerFile: load/create/save, get, mark_*, add_time_adjustment (--shift-missed), reset
    runner.py                    # publish run: loop, retry, stop-on-failure; delete run per account
    step.py                      # revision 5: one publish step with the lock (script and GUI, §17.3)
    __main__.py                  # python -m microblogger.blogger
  publishing/
    base.py                      # Publisher protocol (posts, reactions, records), result types
    bluesky.py                   # BlueskyPublisher adapter
    dry_run.py                   # DryRunPublisher (logs the would-be posts, posts nothing)
    factory.py                   # make_publisher(platform, character, env): bluesky only (BL-10)
  gui/                           # revision 5: the Project Manager (§17.2); imports the core, never imported by it
scripts/
  publish_until_done.py          # operator helper: runs mb-blog until every entry is posted
  convert_revision3.py           # one-off: converts a revision-3 project folder
tests/
  conftest.py                    # project-folder copy fixture, FakePublisher, FakeNetwork, FakeStageRunner, clock
  common/ generator/ blogger/ publishing/
  live/                          # live tests on the two test accounts; only with pytest -m live (MC-34)
test_data/the_gift_of_the_magi/  # manual test project, MM: Della on TES_A, Jim on TES_B
test_data/the three musketeers/  # EPUB source for manual runs and measurements
```

Entry points in `pyproject.toml`:

- `mb-generate = "microblogger.generator.cli:main"`
- `mb-blog = "microblogger.blogger.cli:main"`
- `mb-gui = "microblogger.gui.app:main"` (revision 5)

Both are also runnable as `python -m microblogger.generator` and `python -m microblogger.blogger`.

Prompt paths are resolved in one place (`generator/stages.py`), so moving the prompt files only requires one change (SG-24).

---

## 8. Data flow

The diagram is [design-data-flow.svg](design-data-flow.svg):

![Micro Blogger Phase 1 data flow](design-data-flow.svg)

Summary:

- The Generator reads `project.yaml` and the Source Document (`.txt` or `.epub`), runs stages 1–3 (and stage 4 in `MM` mode) on one part of the source, saves each stage's cache file, validates, appends the part to `chronicle.yaml`, and records the part in `generation-progress.yaml`. A run writes one part; the next run continues from the recorded offset. Each AI call is added to `generation-usage.yaml`.
- The operator may hand-edit `chronicle.yaml`. The Generator re-reads the file before it appends, keeps the edits, and checks only the file format.
- The Blogger reads `project.yaml`, `chronicle.yaml`, and `publication-ledger.yaml`, publishes the next due entry through the publisher of its character's account, and saves the ledger after each entry. With `auto_continue: true`, it first runs the Generator when few entries are left.
- The dry run uses the same inputs but skips the timeline, the platform, and all writes.
- The Project Manager (revision 5) reads all these files to show a project's status, writes `project.yaml` only through the comment-keeping save (§18.5), and runs the Generator and the Blogger as subprocesses. Its own state is in `ongoing_blog/` (§17.5).

Cache, progress and usage files are read only by the Generator. The Blogger ignores them (requirements §7.5).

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
| BL-12 | Overdue entry | Never skipped. Published in order. Missed entries (older than `catch_up_after`) are caught up one per `catch_up_spacing` (BL-32); the schedule does not move unless `--shift-missed` (BL-30, BL-33; revision 5). |
| BL-14 | Transient publish failure | Up to 3 attempts per run (waits 5 s, 15 s), then `failed`; retried on a later run. |
| BL-15 | Permanent publish failure | `failed` with reason; not retried in the same run; not retried on later runs until the content or config changes. |
| BL-17 | Any failed publish | Run stops; later entries untouched. |
| BL-25 | Missing credentials on a normal publish run | Exit 1 before any post. `--testconn` reports them. |
| BL-31 | Dry run | Accelerated; logs would-be posts; exit 0 unless validation fails. Writes nothing. |
| Invalid cache (SG-26) | Cache exists but fails validation | `GenerationError` naming the cache file. Operator deletes it to rerun. |

**Known limits after a crash** (for example a PC reboot):

- A crash after the platform accepted a post but before the ledger was saved leaves the entry unpublished, so it is posted again on the next run. The same happens if a post succeeds but its reply is lost and the retry posts it again.
- A crash in `mb-generate` after `chronicle.yaml` is written but before `generation-progress.yaml` is saved is repaired by the next run. The chronicle records its last part (`generator.last_part`: part number and first entry id). When it is one part ahead of the progress file, the next run removes that part from the chronicle and makes it again from its caches, at no AI cost; it logs a warning. Any other difference between the two files stops the run. A chronicle made before this record existed is checked only for whether the story has started.

---

## 10. Secrets

- Credentials are environment variables only (BL-24). The YAML holds the variable **names** (for example `BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD`), not the values.
- `.env` is loaded from the working directory; variables already set in the environment win. `.env.example` lists the names.
- `ProjectConfig` loading never logs the values. The `RedactingFilter` masks the values of the configured variables in every log record.
- `--testconn` prints only the handle and redacted summaries.
- `.gitignore` covers `*.log`, `.env`, `secrets.*`, and any local secrets file. In `test_data/` it ignores everything except the files it lists, so run output and the operator's own test projects are never committed. `test_data/` contains only fixture YAML and source files with no credentials (BL-22, BL-23, acceptance 9). `tests/test_secrets.py` checks this.
- The OpenAI API key is read from the environment by the Agents SDK. The Generator never prints it.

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
| Late entries, catch-up and time adjustment (BL-11, BL-12, BL-30, BL-32, BL-33, CLI-9) | 6.2, 6.3, 4.1, 18.1–18.3 |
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
| Multi-character blogging (MC-1–MC-34) | 16 |
| Disabled character (MC-35) | 18.6 |
| Language, suggested interval, price file (SG-27–SG-29) | 18.4, 18.7, 18.8 |
| Project Manager (GUI-1–GUI-38, CLI-10) | 17, 18.5, 18.9, 18.10 |

---

## 14. Decisions and assumptions

Status of each item after review.

1. **Pydantic v2.** Decided (operator: yes).
2. **PyYAML.** Decided (operator: OK). The CLIs do not overwrite operator-edited files; the Project Manager writes `project.yaml` only through the comment-keeping save (§18.5, revision 5). It writes the ledger, the caches, the progress and usage files, and the chronicle. The chronicle is appended part by part: the tool re-reads it, keeps hand edits, and checks the format only (changed by the batch feature, operator answer 3).
3. **`allowed_hours` as a soft hint.** Decided (operator: OK). The Generator passes `allowed_hours` and `timezone` to the stage-2 prompt only. The post-check does not enforce them.
4. **Stage 1 chunking.** Decided (operator: OK). Simple heading regex, single-chunk fallback, running summary carried in the prompt.
5. **Late entries.** Closed. Entries are never skipped. Revision 5: lateness no longer moves the schedule; missed entries are caught up (§18.1–§18.3).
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

   Unknown errors are permanent on purpose: the run stops and the operator looks, instead of retrying without end. Known limit: an expired access token would return 400, which is treated as rejected. The client has session-refresh code (a `_refresh_lock` in `atproto_client/client.py`), but it is not confirmed that it covers this case.
8. **Backoff.** Decided (operator: 5 s, then 15 s). Three attempts per run; the waits are constants in `runner.py`.
9. **Web search tool.** Deferred (operator: OK). The pipeline refuses `allow_research: true` until web research is built. When it is added, the hosted web-search tool of openai-agents is used, and its name is confirmed then.
10. **Dry-run scope.** Assumption (not yet confirmed by the operator). The dry run does not require `publishing.origin` or credentials, and it lists every chronicle entry regardless of ledger status, since nothing is published.
11. **Time adjustment without threshold.** Closed by revision 5 (operator, 2026-12-21): the drift it caused (about half a check interval per post) was "very annoying". A late publish no longer changes `time_adjustment`; missed entries are caught up, or shifted once on request (§18.1–§18.3).
12. **EPUB library.** `ebooklib` is used for EPUB reading (operator choice). Automated tests use a small generated EPUB, not the full book.
13. **Batching of long sources (operator answers 1–6, Product-Owner decisions).** Decided. One run writes one part. A part is a slice of the source of about `batch_source_chars` characters, cut at a line break. The post count is a target (`batch_entries`), because the model decides the count after it reads the part. Stage 2 is a rolling plan: each part sees the previous plan. Each part has its own cache files (`cache-part-NNN-<stage>.yaml`). The progress file (`generation-progress.yaml`) holds the source offset, a hash of the source (a changed source is refused), the parts and the settings used. The chronicle grows by appending. Entry ids and offsets are renumbered by the tool, since the model numbers each part from `e-0001` and from `0s`. `--redo-from N` regenerates from part N. `--allow-mixed-settings` lets a run continue with another model or prompt. Auto-continue in `mb-blog` (and in `scripts/publish_until_done.py`) is off by default. The usage log is `generation-usage.yaml`. Deviation from the first proposal: the source slice (not the entry count) is the hard limit, and `batch_source_chars` defaults to 20000 instead of "off", because without a limit a part would have no size.
14. **Temperature.** Decided (2026-12-08). A temperature is sent only to models whose names start with `gpt-4`; newer models reject it with HTTP 400. For them it is not sent and is recorded as `null` (`agent_runner.py`, `_temperature_for`; requirements §7.5).
15. **Model choice for the Musketeers.** Decided by the operator (2026-12-08) after a four-model comparison: `gpt-6-luna` for all three stages, with stage-1 prompt revision 2. The comparison is in [test_data/the three musketeers/tests_models.md](../test_data/the%20three%20musketeers/tests_models.md).
16. **Multi-character blogging (revision 4).** Decided with the operator in the task review (2026-12-18). One configuration file; three story modes; reactions generated in advance by a fourth stage; code (not the model) decides the timing, the mention likes and the missing follows; regeneration by label, one part per run; held-back entries until a reset; no backward compatibility with revision-3 project files. Details in §16. Decisions taken by the agent while the operator was away are in §16.8.
17. **Project Manager (revision 5).** Decided with the operator in the planning of 2026-12-21: NiceGUI in browser mode (Linux and Windows, no system packages); one repository with a one-way import rule; a subprocess per tool run; state and prices in the git-ignored `ongoing_blog/`; the documents moved to `docs/`. Details in §17.
18. **Catch-up instead of drift (revision 5).** Decided (operator, 2026-12-21): `catch_up_after` 30m, `catch_up_spacing` 10m, `--shift-missed`, suggested check interval, interval in minutes (default 10). Details in §18.
19. **Revision 5 core features.** Decided (operator): disabled character (`enabled`), `language: source` (missing field stays `en`), price file replacing the code table, lock file for the script and the app. "Delete everything" (including follows of real people) is not added: `--delete-posts --yes` already prepares the accounts for a re-run.

---

## 15. Out of scope for this design

Per requirements §2.2: several stories in one project folder, replies to the audience, other platforms, live replies, analytics, generation at publish time, a hosted or remote web UI, an always-on service, a wait loop inside the Blogger, and a "brief only" mode. Revision 5 brings into scope a local GUI that runs several projects and calls the Blogger at an interval (§17). None of these appear in the design. Ideas for later are listed in the README under "Future possibilities".

---

## 16. Multi-character blogging (revision 4)

Requirements: section 15 of `requirements.md` (MC-1 to MC-34). This section gives the overview; the details are in the folder readmes.

### 16.1 One configuration file

`project.yaml` (`schema_version: 2`) holds the story, the source, the story mode, the characters with their account variables, the schedule, the content and generation settings, and the publishing settings. `common/project.py` (`load_project`) is the only code that reads it. It validates the schema (`common/models.py`, `ProjectConfig`) and the story-mode rules (MC-1). The generator uses the story, source, character, schedule, content and generation sections; the Blogger uses the characters, the story mode and the publishing section. The generator's change guard compares only models and prompts (as before), so editing publishing settings never affects generation (MC-5).

### 16.2 Chronicle

`chronicle.yaml` is `schema_version: 2`. It lists the story mode and the characters (`id`, `name`) that have entries, and the last `regenerate` label of each character (`generator.regenerated`). Each entry has a `character` and a `kind` (`post`, `reply`, `quote`, `repost`, `like`, `follow`, `unfollow`). Reactions name a `target` entry that comes earlier in the file; follows and unfollows name a `target_character`. File order is still the publication order, and offsets never decrease.

Entry ids stay unique but are no longer in file order after a regeneration: new entries take the next free number, and the chronicle is sorted by offset. Published entries keep their ids, so the ledger stays valid.

Which part an entry belongs to is decided by its offset: each part record in `generation-progress.yaml` stores the offset where the part starts (`offset_base`). `--redo-from N` and the crash repair cut the chronicle at that offset instead of at an entry id, because regenerated entries are inserted among older ones.

### 16.3 Generation

- Stage 1 also returns `knowledge` updates (who learns of whom, how, and the relationship) and `whereabouts` (where each blogger character is and with whom). `generator/knowledge.py` keeps the state: start values from `knows_at_start`, then the updates of each part. It is stored in `generation-progress.yaml` (state after the last part, and the state before each part, so `--redo-from` and regeneration can start from it).
- Stages 2 and 3 plan and write posts per character. Each planned post and each entry has a `character`. Stage 3 is asked for `max_post_length - link_buffer` characters. After stage 3, code replaces placeholders that break MC-12 by the plain name.
- Stage 4 (`interactions`, MM mode only) returns reactions with part-local references (the stage-3 `entry_id`s, or `i-N` for its own replies, for threads). `generator/interactions.py` then, without AI: drops reactions that break the rules (unknown character, unknown target, reacting to oneself, the reacting character does not know the author, a thread deeper than 3 replies, a duplicate like or repost, a follow of someone already followed, an unfollow of someone not followed); adds the like of each mentioned character (MC-16) and the missing follows (MC-18); and sets the offsets (MC-19). The few minutes after an own post, and the time inside the window, come from a hash of the entry ids, so a run is reproducible. A follow that would come after the follower's first reaction to the followed character is moved to one minute before that reaction (unless the pair also has an unfollow in the part).
- Secrets (MC-17 e): posts are public, so the request of every stage in SM and MM mode carries a guideline that a character never posts what they hide from another blogger character (`part_runner._secret_rule`), and the prompts repeat it. This is a prompt rule only; the code cannot check it.
- `chronicle_builder.merge_part` sorts the part's posts and reactions by offset (posts first at equal offsets), gives them the next free ids, maps the part-local references to these ids, and appends them.

### 16.4 Regeneration and new characters

`generator/regeneration.py`. At the start of a run, a character whose `regenerate` label differs from `generator.regenerated` in the chronicle is due for regeneration. Regeneration is recorded in `generation-progress.yaml` (`regenerations`: character, label, next part, and that character's knowledge carried forward). One run regenerates one part of one character, before any new part of the story:

1. Stage 1 runs again on the part (its own cache file), so the knowledge of the regenerated character is known.
2. Stage 2 plans only that character's posts, with the other characters' posts of the part as context.
3. Stage 3 writes them.
4. In MM mode, stage 4 returns only reactions that involve that character.
5. The chronicle loses that character's entries in the part's offset range and the reactions aimed at them, gains the new ones (clamped into the part's range), and is sorted again.

Cache files of a regeneration are named `cache-part-NNN-<stage>-regen-<character>-<label>.yaml`. Replacing a part is idempotent, so a run that stopped between the chronicle and the progress write is repaired by running again (from the caches, at no AI cost). After the last part, the label is stored in the chronicle. A new character without a label simply joins the next part (MC-23). A removed character gets no new entries (MC-24).

### 16.5 Publishing

- `blogger/accounts.py` builds one publisher per account (MM) or one shared publisher (SS, SM) and maps each character to it. The credentials of every listed character are checked first (MC-7).
- `blogger/selection.py` decides which entries a run may publish: the entry's character is listed; in SS and SM mode only posts; its target (for reactions) or target character (for follows) is publishable too. Unpublished entries before the last published entry are held back (MC-29). `next_entry` returns the first publishable, unpublished entry after the last published one.
- `blogger/render.py` builds the text: SM prefix, placeholders turned into names or "Name (@handle)" with a mention link, and the overflow rule (MC-27).
- The publisher interface (`publishing/base.py`) gains `publish(text, reply_to, quote, mentions)`, `like`, `repost`, `follow`, `unfollow`, `list_records`, `delete_record` and `resolve_handle`. A published post records its URI and CID in the ledger. A reply's root is found by following the targets of the chronicle back to the first post.
- `--delete-posts --yes` runs per account: every post, then the likes and reposts of posts by blogger characters, then the follows of blogger characters (MC-30). The ledger records each deletion. An entry whose record is gone is marked at the end, so `--reset-ledger` is allowed.

### 16.6 Short log

`common/logging_setup.py` defers the run header: `log_run_start(..., deferred=True)` writes the header only before the first log record that is not marked quiet. The filter that holds it back sits on each handler, because a logger's own filters do not see records from its child loggers (`microblogger.blogger`). The Blogger marks the "nothing is due yet" and "all entries are published" lines as quiet, so an idle run writes one line (MC-32).

### 16.7 Live tests

`tests/live/` holds tests that use the two test accounts. A `live` marker excludes them from a normal run (`pyproject.toml`: `addopts = "-m 'not live'"`); `uv run pytest -m live` runs them. They need the TES_A and TES_B variables (read from `.env`) and skip with a reason when they are missing. They delete what they create. The normal tests never read `.env`: an autouse fixture blocks it and sets fake credentials, so no result depends on the operator's environment or on test order.

### 16.8 Decisions of the revision-4 work

Taken while the operator was away, then reviewed (they were listed in a review file, now folded in here):

1. **Entries added in the past are held back** (MC-29). An entry that a later part or a regeneration places before the last published entry is not published, because it would break the story's order; a verbose line counts them. They go out after `--delete-posts --yes` and `--reset-ledger --yes`. Alternative not taken: publish them late, out of order.
2. **Reactions only within a part.** Stage 4 sees the posts of the current part only, so a character cannot react in part 2 to a post of the end of part 1. This keeps parts independent (cache, `--redo-from`, regeneration). Alternative: also pass the last posts of the previous part.
3. **One regeneration part per run, before any new part.** With auto-continue, one part per publish run that triggers generation.
4. **`schedule.frequency` is per character**: two characters post about twice as often in total as one.
5. **The first entry is always at `0s`**, also after a regeneration of part 1.
6. **Entry ids are not in file order after a regeneration** (§16.2).
7. **`knows_at_start` entries for characters that are not listed are ignored silently**, so a character can be removed without editing the others.
8. **A follow comes before the first reaction it allows** (§16.3).
9. **Posts before reactions** at equal offsets; a reaction comes at least 2 minutes after its target; one run never publishes entries the schedule has not reached.
10. **`--delete-posts --yes` in MM** deletes the posts of every character account, the likes and reposts of the characters' posts and the follows between the characters, never a follow of another account (MC-30). It needs the credentials of every listed character.
11. **The dry-run line** names the character, the kind and the target; a missing handle shows as `<VARIABLE_NAME>`.
12. **Changing `story_mode` stops `mb-generate`** until `--redo-from 1` (MC-2).

The quality points found in that work (secrets, reaction frequency, hashtags) are known issues of the prompts: see `prompts/readme.md`.

---

## 17. Project Manager (revision 5)

Requirements: section 16 of `requirements.md` (GUI-1 to GUI-38). Built (task B); the detailed design of the package, and its small deviations from this text, are in `src/microblogger/gui/readme.md`.

### 17.1 Technology and process

- **NiceGUI in browser mode.** `mb-gui` (`microblogger.gui.app:main`) starts NiceGUI's local server on `127.0.0.1` and a free port (default 8080), and opens a browser tab on it. Browser mode needs only a web browser from the OS, so it works the same on Linux and Windows. The native-window mode is not used: it needs pywebview and, on Linux, system web-view packages. A Qt app was rejected because the GUI must import the Python core.
- **Python only.** The GUI imports the core for reading: `load_project`, `ProjectConfig`, `LedgerFile`, `selection.publishable`, `scheduler.next_entry`, `held_back`, `due_time`, `missing_credentials`, the usage file model, and the generator's guard of a changed model, prompt or story mode (`pipeline._check_settings` and `_check_mode`, exposed for the app as one public function that returns the reasons instead of raising; no behaviour change). Status and validation are therefore the tools' own.
- **One process for the app, one subprocess per tool run.** Every action that writes (publish step, generate, test connection, delete, reset, shift) runs the existing tool as a subprocess from the repository folder, so `.env` is read as usual. Reasons: the logging setup is global to a process (two projects in one process would write into each other's log), and a run can block for minutes (retries, auto-continue). The app reads the files again when a subprocess ends.
- **Starting a tool.** Every tool runs as `sys.executable -m microblogger.generator`, `-m microblogger.blogger` or `-m microblogger.blogger.step`: the app's own interpreter, so the virtual environment is used without relying on `PATH`. Subprocesses are started with asyncio, so the page stays responsive during a run of several minutes, and with `PYTHONUTF8=1`, so a Windows console code page does not alter their output.
- **`.env` stays the tools' business.** The app does not load `.env` into its own environment. The subprocesses inherit that environment, and an inherited variable wins over `.env` (§10), so values loaded once at start would hide every later edit of `.env` (for example a corrected app password after **Open .env**, GUI-13) until the app restarts. For the "set / missing" display, the app reads `.env` again each time (`dotenv_values`), with the same rule: the environment first.
- **One app per repository folder** (GUI-1). At start, `app.py` takes `ongoing_blog/gui.lock` (process id, port, time taken). When a live app holds it, the new process opens a browser tab on that port and exits. Staleness as for the project lock (§17.3).
- **The app survives the browser.** Closing the tab does not stop the server; opening the address again shows the current state. **Exit** (top bar) and Ctrl+C stop the timers and the server; the running flags stay in the state file.
- **OS integration:** the server runs on the operator's machine, so **Open folder / Open file** use `os.startfile` (Windows) or `xdg-open` (Linux). **Add project** uses an in-app folder browser (the server lists folders), because a browser cannot give a real folder path to the server; a pasted path is also accepted.

### 17.2 Modules (`src/microblogger/gui/`)

Logic modules do not import NiceGUI, so they are tested without a browser (GUI-35). Views import NiceGUI and the logic modules only.

| Module | Responsibility |
| --- | --- |
| `app.py` | `main()`: NiceGUI setup, the page (top bar, splitter: tree on the left, view on the right), Exit, start-up (load the state, resume running projects). |
| `store.py` | `AppState` (pydantic): app settings and the project list of `ongoing_blog/projects.yaml`; load, atomic save. Running flags, intervals, acknowledged log positions, last connection test. |
| `status.py` | `project_status(project_dir, app_entry, now) -> ProjectStatus`: the state (§17.4), its reason in words, and every value of the overview (GUI-8 to GUI-13). Pure apart from reading files; `now` passed in. |
| `logs.py` | Tail of a log file, level of each line, new lines after the acknowledged position, grouping of repeated lines, rotation (GUI-28 to GUI-30). |
| `cost.py` | Totals per project and per model from `generation-usage.yaml` and the price file (GUI-32); price edits written to `ongoing_blog/prices.yaml`. |
| `forms.py` | The mapping between form fields and `ProjectConfig` (and character), the help texts (read from the comments of `docs/project_template.yaml`), the change warnings and the name check (GUI-21 to GUI-23). Saves through the comment-keeping save of `common/` (§18.5). |
| `runner.py` | One `ProjectRunner` per project: the check timer, one action at a time, the stopped-only rule, the subprocess calls, the lock (§17.3). |
| `folders.py` | The folder listing of the in-app folder browser. |
| `views/` | `tree.py`, `overview.py`, `config_form.py`, `characters.py` (list), `character_form.py`, `chronicle.py` (with **Try another origin**, GUI-17), `cost.py`, `logs.py`, `folder_browser.py`, `dialogs.py` (dialogs created in the page layout so the refresh keeps them open, GUI-38; confirmations, typed story id), `restart_wizard.py`. |

Import rule: `gui/` may import `common/`, `generator/`, `blogger/`, `publishing/`; no core module imports `microblogger.gui` (a test walks the core modules' imports).

### 17.3 Running projects

```text
per running project: a one-shot ui.timer(interval), armed again when the check ends
  -> ProjectRunner.tick(): skip if an action is running
     -> subprocess: python -m microblogger.blogger.step PROJECT_DIR --json
        (takes the project lock; one mb-blog publish run; prints one StepResult line)
     -> StepResult: next_entry | nothing_due | busy (process id) | blocked (reason, entry) | done | error (reason)
     -> blocked or done: running flag off; the status (§17.4) then shows Blocked (or Dry run),
        Complete (story complete) or Ready ("generate the next part"); otherwise arm the timer again
```

- **Check timing.** The next check starts one interval after the previous check **ended**, as the script sleeps after each run. A fixed-rate timer would not do: `last_published_at` is taken after the network call, a few seconds into a check, so at the next fixed-rate check `now - last_published_at` would fall a few seconds short of a `catch_up_spacing` equal to the interval (10 minutes each by default), and every missed entry would wait one extra check (§18.2).
- **The publish step** (`blogger/step.py`, task A2) is the body of `publish_until_done.py`'s loop, moved into the package so the app can use it (scripts are not part of the installed package; operator, 2026-12-22). The script calls it in-process in its loop; the app runs it as a subprocess. It holds the lock, runs the normal publish path (`mb-blog PROJECT_DIR`, with auto-continue as configured; when nothing is left, auto-continue gets its chance as in the script), and reports the result. The catch-up (§18.2) is part of the Blogger, so the step needs nothing extra.
- **Step result.** With `--json`, the result is one line of ASCII JSON, the last line of standard output (the run's console log lines come before it): `{"result": ..., "exit_code": ..., "entry": ..., "due": ..., "missed": ..., "reason": ..., "process": ...}` (next entry id, its due time in UTC, the count of missed entries, a one-line reason, the process id of a busy lock; `null` when not relevant). The results follow the script's stop rules, so the app and the script stop for the same causes:

  | Result | When | App | Script |
  | --- | --- | --- | --- |
  | `busy` | the lock is held by a live process; nothing runs | skips this check, keeps running | prints one line, waits |
  | `blocked` | `publishing.dry_run: true`; the next entry failed permanently; or a stated error, or a non-zero exit without a failed next entry (a cause the next run repeats: invalid file, no origin, missing credentials, ledger of another story) | running off; the status (§17.4) shows the cause: Blocked, or Dry run | stops (exit 1) |
  | `done` | nothing left to publish after auto-continue (if on) had its chance | running off, Complete or Ready | stops (exit 0) |
  | `error` | the run recorded a transient failure; the next check retries it | keeps running | waits |
  | `next_entry` / `nothing_due` | exit 0, with / without a publish | keeps running | waits |

  A subprocess that ends without a result line (a crash) counts as `error`, with its exit code and its last output line as the reason.
- **Lock file** `.microblogger.lock` in the project folder (task A2): created exclusively, holds the process id and the start time; removed at the end of the run. A lock is stale when its process no longer exists or when its start time is before the machine's boot time (a reused process id); a stale lock is taken over (removed, then created exclusively again, so of two processes that race only one gets it and the other gets *busy*), with a warning (the step writes it to `blogger.log`, so the badge counts it; the app shows its own). A lock held by a live process gives the step result *busy*: the app skips that check and keeps the project running, and the script waits for the next interval; an app action is refused with "The project is busy (process N)" (GUI-25). The step and every app action that writes take it: the step takes it itself, with its own process id; for an action that runs a command-line tool, the app takes it before it starts the subprocess, then records the subprocess's process id in it, and removes it when the subprocess ends, because the tools do not take it. So the lock stays valid while the tool runs even if the app stops first; once that tool has ended, the lock is stale and is taken over. A tool started by hand does not (known limit; operator, 2026-12-22). No new dependency (NFR-2): whether a process exists is checked with `/proc` on Linux and `OpenProcess` through `ctypes` on Windows, never with `os.kill(pid, 0)`, which ends the process on Windows; the boot time comes from `/proc/stat` (`btime`) and from `GetTickCount64`.
- **Interval** in minutes, default 10 (GUI-7). The overview shows the chronicle's `suggested_check_interval` (§18.4), limited to `catch_up_after`, with **Use suggested**, and warns when the interval is longer than `catch_up_after` (GUI-9).
- **Actions** (GUI-16 to GUI-20) map to subprocesses of the tools with fixed arguments (`--yes` is given only after the app's own confirmation dialog). The restart wizard runs its steps in order; at a non-zero exit it shows the cause and the choices of the reset path (GUI-19: retry, Reset anyway for the reset step, Stop here) and does not run the steps already done again. **Reset failed entry**, **Reset anyway** and **Set origin** write in-process: `LedgerFile.clear_failure`, `LedgerFile.reset` and the comment-keeping save, under the lock.
- **While the app is closed** nothing is published; on the next start the running projects resume and the missed entries are caught up (§18.2).

### 17.4 Status rules

`status.py` computes the state in this order; the first match wins:

1. **Blocked** (red): `project.yaml` missing, invalid, or schema version 1; source file missing; next entry failed permanently; generation blocked (models or prompts changed) while nothing is left to publish; the last run failed for a reason the next run repeats (missing credentials, no origin, ledger of another story). For a project that is not running and not in a dry run, a missing chronicle, a missing origin or missing credentials shows Blocked for Run (a dry run needs none of them, BL-31).
2. **Dry run** (grey): `publishing.dry_run: true`.
3. **Complete** (check mark): every publishable entry published and the story complete (`generation-progress.yaml`).
4. **Running with new warnings** (yellow): running, and the logs have WARNING or ERROR lines after the acknowledged position.
5. **Running** (blue): running; the reason shows the next post's local time, or "catching up (N missed)".
6. **Ready** (green).

Which log lines are new warnings, and which states are Blocked: a transient failure, an auto-continue failure while entries are left, a delete stopped by the rate limit, links removed or a post cut, a chronicle repair are warnings (yellow); a permanent failure and errors before any post are Blocked (red), and Blocked comes from the files, not from the log, so it clears when the cause is fixed. The badge (GUI-28) counts new WARNING and ERROR lines; repeated identical lines are grouped.

### 17.5 State file

`ongoing_blog/projects.yaml` (git-ignored with the whole `ongoing_blog/` folder):

```yaml
schema_version: 1
settings: { default_interval_minutes: 10, show_utc: false }
projects:
  - name: "The Gift of the Magi"
    path: "/home/user/MyHeroBlog/test_data/the_gift_of_the_magi"
    running: true
    interval_minutes: 10
    acknowledged: { blogger.log: 18234, generator.log: 0 }   # byte offsets
    last_testconn: { at: "2026-12-21T10:00:00Z", ok: true, summary: "2 accounts OK" }
```

### 17.6 Screen

One page, two panes; the top bar holds **Add project**, the count of running projects, **Settings** and **Exit**. The tree shows each project (status dot, title, badge, tooltip with the reason) (the project node opens the overview) with the children Configuration, Characters (the characters list, GUI-37; one node per character with an enabled / disabled / missing-credentials dot, and "Add character"; no Remove: a character is removed by a hand edit, GUI-21), Chronicle, Cost and Logs.

The layout sketch and the form tables below were approved by the operator in the planning of revision 5 (2026-12-21). They are the reference for task B, together with GUI-8 to GUI-23. The values in the sketch are examples. The form help texts live in `docs/project_template.yaml` (§18.10).

**Layout sketch:**

```text
+--------------------------------------------------------------------------------------+
| Micro Blogger - Project Manager      [+ Add project]  Running: 2   [Settings] [Exit] |
+-------------------------------+------------------------------------------------------+
| (B) The Gift of the Magi  [3] |  THE GIFT OF THE MAGI                     (B) Running |
|   +- Configuration            |  Folder: test_data/the_gift_of_the_magi [Open folder] |
|   +- Characters               |  Mode: MM   Platform: bluesky   Dry run: off          |
|   |   +- (o) Della            |  Checks every 10 min (suggested 10); next 14:20       |
|   |   +- (o) Jim              |  [Stop]  [Publish now]  [Test connection]             |
|   |   +- [+ Add character]    |  [Generate next part]  [Restart story...]             |
|   +- Chronicle                |------------------------------------------------------|
|   +- Cost                     |  Next post   e-0014 della  Sat 20 Dec 18:00 (local)   |
|   +- Logs                (3)  |              "Found the perfect platinum fob..."      |
|                               |  Last post   e-0013 della  Sat 20 Dec 06:02 (local)   |
| (G) The Three Musketeers      |  Published   13 of 25 publishable  (0 failed)         |
| (R) My new book               |  Schedule    on time  (or: 4 missed, catch-up ~15:10) |
|                               |  Book        part 1 of ~1, story complete             |
|                               |  Generation  1 part, 9,800 tokens  [Cost details]     |
|                               |  Characters  Della  last e-0013 / next e-0014 18:00   |
|                               |              Jim    last e-0012 / next e-0015 20:10   |
|                               |  Problems    3 new warnings [Show] [Acknowledge all]  |
+-------------------------------+------------------------------------------------------+
  (R)/(G)/(B)/(Y)/(grey)/(check) status dot; [3] count of new (unacknowledged) warnings and errors
```

**The tree:**

- Project node: status dot, name (`story.title`), and a badge with the count of new warnings and errors. A tooltip shows the status reason (for example "next post 18:00" or "missing BLUESKY_HANDLE_FOR_TES_A").
- Clicking the project node opens its overview; the selected node stays marked (GUI-38). Every clickable control has a tooltip that says why or when to use it (GUI-36).
- Children: **Configuration**, **Characters** (opens the characters list; one node per character, with a small dot: enabled, disabled, or missing credentials; plus "Add character"), **Chronicle**, **Cost**, **Logs**.
- Right-click on a project (or a "..." button): Open folder, Remove from list, Run/Stop.

**Configuration form.** One form per section, with **Save / Cancel**, validation and change warnings as in GUI-22 and GUI-23. Fields, from `ProjectConfig` (`schema_version` is fixed and hidden):

| Section | Field | Widget and help |
| --- | --- | --- |
| Story | `story_mode` | Three option buttons, SS / SM / MM, of which exactly one is selected; the README's mode table as help; checked against the character list. |
| | `story.id` | Text, URL-safe; "matches the chronicle and the ledger; do not change after publishing". |
| | `story.title`, `story.description` | Text, text area. |
| Source | `source.document_path` | File picker limited to the project folder; `.txt` or `.epub`. |
| | `source.start_marker` | Multi-line text, with a preview of the first lines of the story after the marker. |
| Interactions | `interaction_level` | low / normal / high; MM only. |
| Schedule | `schedule.timezone` | Searchable list of time zones. |
| | `schedule.frequency` | Number + unit (m, h, d); "per character". |
| | `schedule.max_posts_per_calendar_day` | Optional number. |
| | `schedule.allowed_hours` | 24 toggle chips; "a hint for the AI only; not enforced". |
| Content | `content.language` | Choice: **"same as the source text"** (`source`) or a language code. |
| | `content.writing_style` | Text area. |
| | `content.guidelines` | Editable list (add, remove, reorder). |
| | `content.max_post_length`, `content.link_buffer` | Numbers; shows "the AI writes at most N characters". |
| Generation | `generation.models.*` | One combo box per stage (`interactions` only in MM); free text allowed. |
| | `generation.allow_research` | Checkbox, **disabled**, with "not available yet". |
| | `generation.batch_source_chars`, `generation.batch_entries` | Numbers; shows the estimated number of parts for the book. |
| Platform | `platform` | Read-only "bluesky". |
| Publishing | `publishing.origin` | Date-time picker (see **Set origin**, GUI-20); empty allowed. |
| | `publishing.dry_run` | Checkbox; "on: nothing is ever posted". |
| | `catch_up_after`, `catch_up_spacing` | Durations, with help: when an entry counts as missed, and the spacing of the catch-up (BL-32, §18.2). |
| | `auto_continue`, `continue_when_unpublished_below` | Checkbox + number; "generation costs money". |
| | `verbose` | Checkbox. |

**Character form.** One form per character, same **Save / Cancel**; it still writes the one `project.yaml`. **Add character** opens it empty (in SM mode the account fields are copied from the other characters) and runs the name check (GUI-23). There is no Remove character (GUI-21).

| Field | Widget and help |
| --- | --- |
| `id` | Text, URL-safe; locked once the character has entries (warn to change). |
| `name`, `identity`, `perspective` | Text, text area, text. |
| `handle_env`, `app_password_env` | Variable names with a "set" / "missing" indicator; never the values. In SM mode, editing one character's account edits all. |
| `service_url` | Text, default `https://bsky.social`. |
| `knows_at_start` | Table: other character (drop-down) + relationship text. |
| `regenerate` | Label text + **Regenerate character**. |
| `enabled` | Checkbox (MC-35). |

---

## 18. Core changes of revision 5

Requirements: BL-30, BL-32, BL-33, MC-35, SG-27 to SG-29, CLI-9, CLI-10, GUI-24, GUI-25. Built in task A2 (the lock itself lives in `common/lock.py`, used by `blogger/step.py`); the folder readmes describe the code.

### 18.1 Fixed time adjustment

`runner.py` no longer calls `add_time_adjustment` after a late publish. The ledger's `time_adjustment` keeps its value as a fixed shift (an existing ledger, such as the Musketeers', keeps its shift). It changes only through `--shift-missed` and `--reset-ledger`. This closes §14 item 11.

### 18.2 Catch-up of missed entries

Pure functions in `blogger/scheduler.py` (`now` passed in):

```text
due      = origin + time_adjustment + entry.publish_after
missed   = unpublished and due < now - catch_up_after
publish entry now if:
    due <= now and not missed                                  # normal delay between checks
    or missed and (last_published_at is None
                   or now - last_published_at >= catch_up_spacing)
after a missed entry is published, the run stops for this check; the next check continues (operator, 2026-12-22).
catch-up end estimate = now + (missed count - 1) * step                                   (shown by the GUI)
    step = check interval * ceil(catch_up_spacing / check interval), at least one check interval
```

`last_published_at` is the latest `published_at` in the ledger. A run whose next entry is missed but must wait for the spacing publishes nothing, exits 0 and writes one quiet line (MC-32), for example `entry e-0033 is missed; catching up, next publish at …`. The estimate counts the entries missed now; entries that become missed during the catch-up make it longer. Order is never changed (BL-12, BL-13), held-back entries stay held back (MC-29). Worked example: origin 08:00, entries every 2 h, app closed from 09:00 to 15:00. At 15:00 the entries due at 10:00, 12:00 and 14:00 are missed: they are published at 15:00, 15:10 and 15:20; the entry due at 16:00 is published at 16:00 (next check after it). With a 10-minute check interval, a normal post is at most about 10 minutes late, and that delay does not carry over. With a check interval longer than the spacing, one missed entry goes out per check.

The settings are `publishing.catch_up_after` (default `30m`, at least `1m`) and `publishing.catch_up_spacing` (default `10m`, `0s` allowed) in `PublishingConfig`, as duration strings; a shorter `catch_up_after` is refused by the configuration check (requirements §7.3). Changing them never affects generation (MC-5).

### 18.3 `--shift-missed`

`mb-blog PROJECT_DIR --shift-missed`: finds the first missed entry, adds `now - due` of that entry to `time_adjustment`, saves the ledger, logs the shift, and publishes nothing. The next run finds the story on time. Refused in a dry run; with no missed entry it changes nothing. It needs `publishing.origin` and the chronicle, not the credentials: it posts nothing, and MC-7 asks for credentials only for publish runs, connection tests and deletions.

### 18.4 Suggested check interval

A function in `chronicle_builder.py` computes `suggested_check_interval` (minutes). It is called every time the generator writes the chronicle (a new part and the crash-repair cut in `pipeline.py`, a regeneration in `regeneration.py`), and the value is stored in the free-form `generator` block next to `last_part`. Rule (SG-28): gaps between consecutive `post` entries (all characters together), their 10th percentile (nearest rank: the ⌈n/10⌉-th smallest of the n gaps), halved, rounded down to a multiple of 5 minutes, limited to 5–60; 60 when there are fewer than two posts. Example: posts about every 4 hours give 60; posts every 20 minutes give 10. The app and the script show the value limited to the project's current `catch_up_after` (30 by default), so the 4-hour example is shown as 30 (RR-1 of the requirements review). The limit is applied when shown, not stored, so changing `catch_up_after` never touches the chronicle (MC-5).

### 18.5 Comment-keeping save of `project.yaml`

A function in `common/` (for example `common/project_writer.py`, `save_project(path, changes)`) loads the file with ruamel.yaml (round-trip mode), applies the changes, dumps the result to a string, validates that string with the same checks as `load_project` (the revision-3 refusal, `ProjectConfig` and `check_project`; `load_project` is split so that both use the same checks, MC-4), and writes it atomically only when the check passes. Like `load_project`, the check does not look for the source file: a missing source shows as Blocked (§17.4), not as a save error.

`changes` gives new values by key path. Mappings are changed key by key, and the `characters` list item by item at the same position, with a new character appended (the app never removes one, GUI-21), so a renamed character id stays the same item and the comments of every unchanged key stay in place. Comments, key order, quotes and the file's line endings (the test project's file is CRLF) are kept, and long lines are not wrapped. PyYAML stays the reader everywhere else; ruamel.yaml is used only by this writer, by the reader of the template's help texts (§18.10) and by the template test.

### 18.6 Disabled character

`CharacterConfig.enabled: bool = True`. `ProjectConfig` gains a helper for the enabled characters. A disabled character is treated as not listed (MC-24, MC-35) everywhere except in the delete run:

- **Configuration check** (`check_project`): the story-mode rules count the enabled characters only (MC-1); duplicate ids are still checked over every listed character.
- **Generation:** the character lines and the mention rule of the stage requests and the writers (`part_runner.py`, `pipeline.py`), the `knowledge.py` start values (`knows_at_start` entries about a disabled character are ignored), the stage-4 checks, and the due regenerations (`regeneration.py`: a changed label on a disabled character waits until it is enabled again).
- **Publishing:** `selection.py` (its entries, the reactions to them and the follows of it are not publishable); `render.py` writes its placeholders as the plain name (MC-26); the publish run and `--testconn` build the accounts and check the credentials of the enabled characters only (`accounts.py`, `missing_credentials`; MC-7).
- **Delete run:** builds the accounts of every listed character, so the credentials of a disabled character are needed there (MC-7).

Re-enabling needs a `regenerate` label to fill the missed parts, as for a new character (MC-23); its unpublished entries placed before the last published entry are held back (MC-29).

### 18.7 Language of the source

`content.language` keeps its default `en`. The value `source` changes the line that `part_runner._project_lines` sends to every stage from `Language: <code>` to a rule: "write every post and every reaction in the language of the source text". A prompt rule only, like the secret rule.

### 18.8 Price file

`generator/usage.py` reads `ongoing_blog/prices.yaml` (path from the repository folder, the working directory of the tools) instead of the constant table:

```yaml
schema_version: 1
models:
  gpt-6-luna: { input_per_million: 0.10, output_per_million: 0.50 }
```

A missing file, an invalid file (warning in `generator.log`) or a model without a price gives `estimated_usd: null`. The Cost view edits the same file. The path is a parameter with this default, so the tests pass their own file and never read the operator's (as they never read `.env`, §16.7).

### 18.9 Publish step, interval and lock

`publish_until_done.py` keeps its options and messages; its loop calls `blogger/step.py` (§17.3). `--interval` is in minutes (default 10, minimum 1). At start it prints the chronicle's suggested check interval (limited to `catch_up_after`) and warns when `--interval` is longer than `catch_up_after`. When the step returns *busy*, it prints one line and waits for the next interval; the other results act as in the table of §17.3. The "[S]top / [R]eset" question stays in the script; the app uses **Reset failed entry** instead. The step closes its log handlers when it ends, so no log file stays open between two checks of the script (Windows cannot rename an open file; **Rotate log**, GUI-30).

### 18.10 Template

`docs/project_template.yaml`: every field with a comment (the GUI's help texts: the help text of a field is the comment lines directly above its key followed by the comment at the end of its line; `forms.py` reads them with ruamel.yaml), story mode SS with one character, `dry_run: true`, `origin: null`, `auto_continue: false`, `language: source`, the catch-up defaults, placeholders for the story and the source. The placeholders are valid values (for example `id: "my-story"`, `document_path: "./source.txt"`, a character `hero` with `BLUESKY_HANDLE_FOR_HERO` and `BLUESKY_APP_PASSWORD_FOR_HERO`: names that no `.env` sets yet, so a new project never uses an existing account by accident and shows its credentials as missing until the operator names their own), so a project made from the template loads at once and each form can be saved on its own (Save checks the whole file, GUI-22); until the source exists, the project shows Blocked (§17.4). A test loads the template as is with `load_project`, and again with the placeholders filled.
