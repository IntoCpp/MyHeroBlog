# Micro Blogger: Design

This is the design overview for the whole project. The detailed design of each code folder is in that folder's readme (see the table below). The user-facing description is in the root [README.md](README.md), and the specification is [requirements.md](requirements.md).

**Status:** Revision 4 (multi-character blogging, §16). Revision 2 was approved by the operator; after the initial development phase it lived in the README's "Design" section. Revision 3 moved it back to this file. Revision 4 adds several characters per story, one configuration file, the interactions stage, and linked interactions between accounts. Requirement IDs (SG-, BL-, CLI-, ERR-, T-, NFR-) refer to `requirements.md`.

**Section numbers.** The § numbers are kept from the original design document, because `requirements.md` and the folder readmes cite them. Sections that are not in this file are in the folder readmes:

| Sections | Topic | Where |
| --- | --- | --- |
| §1–3, §8–10, §13–15 | Overview, technology, layout, data flow, errors, secrets, traceability, decisions | This file |
| §4 | Shared components (models, files, logging, errors) | [src/microblogger/common/readme.md](src/microblogger/common/readme.md) |
| §5 | Story Generator (CLI, pipeline, stages, agent runner, source reader, validation, chronicle, progress and usage files) | [src/microblogger/generator/readme.md](src/microblogger/generator/readme.md) |
| §6 | Blogger (CLI, publish run, scheduler, retry, dry run, ledger, connectivity test) | [src/microblogger/blogger/readme.md](src/microblogger/blogger/readme.md) |
| §7 | Publishing interface and Bluesky adapter | [src/microblogger/publishing/readme.md](src/microblogger/publishing/readme.md) |
| §11 | Testing design | [tests/readme.md](tests/readme.md) |
| — | Prompts for the four AI stages | [prompts/readme.md](prompts/readme.md) |
| §16 | Multi-character blogging (overview; details in the folder readmes) | This file |

§12 is cited in the traceability table (§13) but is not present in the current documents.

---

## 1. Overview and principles

Micro Blogger is two independent command-line utilities that share one small Python package:

- **Story Generator** (`mb-generate`): reads `project.yaml` and a Source Document (plain text or EPUB), runs the AI stages on one part of the source (three stages, plus the interactions stage in `MM` mode), and appends the result to `chronicle.yaml`.
- **Blogger** (`mb-blog`): reads `project.yaml`, `chronicle.yaml`, and `publication-ledger.yaml`, publishes entries through a publisher interface (one session per account), and updates the ledger.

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

1. **Proportional.** One package, two CLIs, one publisher interface with one adapter. No plugin system, no database, no queue, no web framework.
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

## 3. Repository layout

```text
README.md                        # user manual, maintenance, project documents
design.md                        # this file
requirements.md                  # Phase 1 specification
test-manual-by-operator.md       # manual acceptance runs left to do; deleted when empty
bluesky_how.md                   # how to create the Bluesky account
design-data-flow.svg             # diagram linked from §1 and §8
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
    usage.py                     # usage log and the price table for the cost estimate
  blogger/
    cli.py                       # argparse + main(); publish / dry-run / testconn / reset / delete; auto-continue
    config.py                    # origin and credential checks (project.yaml is read by common/project.py)
    accounts.py                  # one publisher per account; character -> publisher
    render.py                    # SM prefix, mentions, overflow (MC-26, MC-27)
    selection.py                 # which entries a run may publish; held-back entries (MC-24, MC-25, MC-29)
    scheduler.py                 # pure due-time and next-entry functions
    ledger.py                    # LedgerFile: load/create/save, get, mark_*, add_time_adjustment, reset
    runner.py                    # publish run: loop, retry, stop-on-failure; delete run per account
  publishing/
    base.py                      # Publisher protocol (posts, reactions, records), result types
    bluesky.py                   # BlueskyPublisher adapter
    dry_run.py                   # DryRunPublisher (logs the would-be posts, posts nothing)
    factory.py                   # make_publisher(platform, character, env): bluesky only (BL-10)
scripts/
  publish_until_done.py          # operator helper: runs mb-blog until every entry is posted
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
| BL-12 | Overdue entry | Never skipped. Published in order; lateness goes to `time_adjustment` (BL-30). |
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

## 14. Decisions and assumptions

Status of each item after review.

1. **Pydantic v2.** Decided (operator: yes).
2. **PyYAML.** Decided (operator: OK). The tool does not overwrite operator-edited files. It writes the ledger, the caches, the progress and usage files, and the chronicle. The chronicle is appended part by part: the tool re-reads it, keeps hand edits, and checks the format only (changed by the batch feature, operator answer 3).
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

   Unknown errors are permanent on purpose: the run stops and the operator looks, instead of retrying without end. Known limit: an expired access token would return 400, which is treated as rejected. The client has session-refresh code (a `_refresh_lock` in `atproto_client/client.py`), but it is not confirmed that it covers this case.
8. **Backoff.** Decided (operator: 5 s, then 15 s). Three attempts per run; the waits are constants in `runner.py`.
9. **Web search tool.** Deferred (operator: OK). The pipeline refuses `allow_research: true` until web research is built. When it is added, the hosted web-search tool of openai-agents is used, and its name is confirmed then.
10. **Dry-run scope.** Assumption (not yet confirmed by the operator). The dry run does not require `publishing.origin` or credentials, and it lists every chronicle entry regardless of ledger status, since nothing is published.
11. **Time adjustment without threshold.** Assumption (not yet confirmed by the operator). Every late publish adds its full lateness to `time_adjustment`, including a few seconds of normal delay between runs.
12. **EPUB library.** `ebooklib` is used for EPUB reading (operator choice). Automated tests use a small generated EPUB, not the full book.
13. **Batching of long sources (operator answers 1–6, Product-Owner decisions).** Decided. One run writes one part. A part is a slice of the source of about `batch_source_chars` characters, cut at a line break. The post count is a target (`batch_entries`), because the model decides the count after it reads the part. Stage 2 is a rolling plan: each part sees the previous plan. Each part has its own cache files (`cache-part-NNN-<stage>.yaml`). The progress file (`generation-progress.yaml`) holds the source offset, a hash of the source (a changed source is refused), the parts and the settings used. The chronicle grows by appending. Entry ids and offsets are renumbered by the tool, since the model numbers each part from `e-0001` and from `0s`. `--redo-from N` regenerates from part N. `--allow-mixed-settings` lets a run continue with another model or prompt. Auto-continue in `mb-blog` (and in `scripts/publish_until_done.py`) is off by default. The usage log is `generation-usage.yaml`. Deviation from the first proposal: the source slice (not the entry count) is the hard limit, and `batch_source_chars` defaults to 20000 instead of "off", because without a limit a part would have no size.
14. **Temperature.** Decided (2026-12-08). A temperature is sent only to models whose names start with `gpt-4`; newer models reject it with HTTP 400. For them it is not sent and is recorded as `null` (`agent_runner.py`, `_temperature_for`; requirements §7.5).
15. **Model choice for the Musketeers.** Decided by the operator (2026-12-08) after a four-model comparison: `gpt-6-luna` for all three stages, with stage-1 prompt revision 2. The comparison is in [test_data/the three musketeers/tests_models.md](test_data/the%20three%20musketeers/tests_models.md).
16. **Multi-character blogging (revision 4).** Decided with the operator in the task review (2026-12-18). One configuration file; three story modes; reactions generated in advance by a fourth stage; code (not the model) decides the timing, the mention likes and the missing follows; regeneration by label, one part per run; held-back entries until a reset; no backward compatibility with revision-3 project files. Details in §16. Decisions taken by the agent while the operator was away are listed in `review-multi-character.md`.

---

## 15. Out of scope for this design

Per requirements §2.2: several stories at the same time, replies to the audience, other platforms, live replies, analytics, generation at publish time, a web UI, a scheduler process, a built-in wait loop, and a "brief only" mode. None of these appear in the design. Ideas for later are listed in the README under "Future possibilities".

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
