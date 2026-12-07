# Work plan: Micro Blogger, Phase 1

**Status:** Initial development (Phases 0 to 5) is closed at the cut described in section 12. Work after the cut (adjustments and new features) is tracked in section 12 only. Revision 3 of the plan.
**Inputs:** `requirements.md` (revision 3), `design.md` (revision 2), `README.md` §2 (development approach), `.claude/rules/project-documentation.md`, `bluesky_how.md`.

---

## 1. Principles

- **One phase at a time.** Each phase ends with a green `pytest` run (requirements T-3). The next phase does not start while tests fail.
- **Tests with the code.** Each module gets tests in the same phase. No live services: Bluesky and the OpenAI API are always faked in automated tests (T-4, T-7). The only exception is the manual check, marked **[operator input]**.
- **Documentation in the same change.** Each phase updates the readmes of the folders it creates or changes (project-documentation rule). It also updates the root `README.md` User Manual and Developer sections, as listed in each phase. Behaviour changes update `requirements.md` or `design.md` in the same phase.
- **Operator gates.** The operator reviews this plan before development starts. After that, each phase is started by an explicit request. Steps that need the operator's accounts, keys, or review are marked **[operator input]**.
- **No commits without a request.** Each phase report ends with a one-line suggested commit message. The operator approves it, and only then is anything committed.
- **Proportional.** Nothing outside the design is added (requirements §2.2, NFR-10).

---

## 2. Phase summary

| Phase | Goal | Depends on | Ends when |
| --- | --- | --- | --- |
| 0 | Environment: uv, dependencies, `.env`, pytest, smoke test, entry-point stubs | nothing | `uv run pytest` green; both `--help` commands work; `.env` created and the OpenAI key requested |
| 1 | Shared foundation: durations, errors, models, file I/O, source reader, logging, `.env` loading | 0 | Validation, source, file, logging, and env tests green; fixture YAML validates |
| 2 | Story Generator without AI: cache, validation, chronicle builder, pipeline, CLI with a fake stage runner | 1 | Acceptance criterion 1 covered with fake stages; **review gate** before Phase 3 |
| 3 | Blogger core with a fake publisher: scheduler, ledger, time adjustment, dry run, runner, CLI | 2 | Acceptance criteria 4, 5, 6, 8 covered; the Phase 2 chronicle is accepted by `--dry-run` |
| 4 | Bluesky adapter, factory, real `--testconn`, credential checks, secrets check | 3 | Adapter and `--testconn` tests green; secrets check green |
| 5 | Real AI stages, prompts (operator-reviewed), model and settings logging, manual end-to-end runs, documentation hand-over | 2, 4 | Manual runs recorded by the operator; `design.md` replaced by a Design section in `README.md` |

Phase 2 (Generator) comes before Phase 3 (Blogger) on purpose. Generator work may show that the chronicle or the design needs to change, and it is cheaper to find that before the Blogger is built on top of it.

---

## 3. Phase 0: Environment — DONE

**Goal:** a working Python project that installs with uv, runs pytest, and starts both utilities. The OpenAI key is requested here.

**Tasks**

1. Check that uv is installed (`uv --version`). Install it if missing.
2. Create `pyproject.toml`:
   - Package `microblogger`, source layout `src/microblogger`, Python 3.12.
   - Runtime dependencies: `openai-agents`, `atproto`, `pydantic`, `pyyaml`, `ebooklib`, `python-dotenv`.
   - Dev dependency: `pytest`.
   - Entry points: `mb-generate = "microblogger.generator.cli:main"`, `mb-blog = "microblogger.blogger.cli:main"`.
   - pytest settings: `testpaths = ["tests"]`, `pythonpath = ["src"]`.
3. Create `uv.lock` with `uv lock` / `uv sync`.
4. Create the package skeleton from design §3: `src/microblogger/__init__.py` and empty subpackages `common/`, `generator/`, `blogger/`, `publishing/` (each with `__init__.py`).
5. Create `.gitignore`: `.venv/`, `__pycache__/`, `*.log`, `.env`, `secrets.*`, `*.tmp`, `.pytest_cache/`.
6. Create `.env.example` with the variable names and no values (`OPENAI_API_KEY=`, `BLUESKY_HANDLE=`, `BLUESKY_APP_PASSWORD=`). This file is committed.
7. Create `.env` from the example. Leave `OPENAI_API_KEY` empty. **[operator input]** Stop here and ask the operator to add the OpenAI API key to `.env`. The operator has used `openai-agents` in other projects, so the key is the operator's to add. The agent does not ask for the key value in chat.
8. Create stub entry points: `main()` in `generator/cli.py` and `blogger/cli.py` that print the package version and exit 0. Real argparse comes in later phases.
9. Create `tests/conftest.py` (empty for now) and `tests/test_smoke.py`: imports the package, checks the version string, and checks that both `main` functions are callable.
10. Create readmes for the folders this phase creates, following the rule:
    - `src/microblogger/readme.md` (overview of the subpackages);
    - `src/microblogger/common/`, `generator/`, `blogger/`, `publishing/` each get a `readme.md`;
    - `tests/readme.md` (the main test folder only; the subfolders `tests/common/` and so on get no readme);
    - `test_data/readme.md` (one readme for the whole test-data folder, see decision below).
    The root `README.md` is not changed in this phase.

**Decision recorded:** `test_data/` stays at the repository root, with one readme. The requirements name that folder (T-2 and §4), and moving it under `tests/` would need a requirements change for little gain. If it is moved later, the change is one requirements edit and one folder move.

**Exit criteria**

- `uv sync` succeeds on Windows.
- `uv run pytest` passes (the smoke test).
- `uv run mb-blog --help` and `uv run mb-generate --help` exit 0.
- `.env` exists, is ignored by git (`git check-ignore .env` confirms), and the operator has been asked for the OpenAI key.

**Report:** the suggested commit message for this phase.

---

## 4. Phase 1: Shared foundation — DONE

**Goal:** everything both utilities need, with no generation, publishing, or AI logic.

**Modules** (design §4, §5.5)

| Module | Content |
| --- | --- |
| `common/errors.py` | `ConfigError`, `FileMissingError`, `ValidationError`, `GenerationError`, `LedgerMismatchError`, `PublishError`; exit code mapping |
| `common/durations.py` | parse `"0s"`, `"12h"`, `"1d"` to `timedelta`; format back to a string; reject invalid values |
| `common/models.py` | pydantic models: `GenerationRequest`, `Chronicle`, `ProjectConfig`, `Ledger` (with `time_adjustment`), `CacheFile`; rule checks from requirements §7 |
| `common/files.py` | `load_yaml(path, model)`, `save_yaml_atomic(path, data)`, `resolve_project_paths(dir)` |
| `common/source.py` | `read_source(path)`: `.txt` as UTF-8; `.epub` via `ebooklib` in spine order with markup removed; other extensions rejected |
| `common/logging_setup.py` | `setup_logging(project_dir, log_name, verbose)`, `log_verbose(text)`, `RedactingFilter` |
| `common/env.py` | `load_dotenv_file()`: loads `.env` from the project root or the working directory without overriding variables already set in the environment |

**Model change:** `CacheFile` gets a `parameters` mapping next to `model` (see §10 for the requirements and design edits). It records the model settings used for the AI call.

**Tests**

- `tests/common/test_durations.py`: valid and invalid strings.
- `tests/common/test_models.py`: each model against valid and invalid YAML. Rules: duplicate `entry_id`, first offset not zero, decreasing offsets, text over `max_post_length`, missing `document_path`, unknown platform, `story_id` format, unsupported source extension. Also: the sample files in `test_data/the_gift_of_the_magi/` validate.
- `tests/common/test_files.py`: missing file (ERR-2), invalid file names the field (ERR-1), atomic write leaves the old file intact when the write fails.
- `tests/common/test_source.py`: `.txt` read; `.epub` generated in the test (small, a few chapters) returns text in order without markup; unsupported extension rejected.
- `tests/common/test_logging.py`: `log_verbose` writes nothing without `-v` and writes with it; secrets from the environment are masked.
- `tests/common/test_env.py`: values from `.env` are loaded; a variable already set in the environment is not overwritten; a missing `.env` is not an error.

**Fixtures** (`tests/conftest.py`): `project_dir(tmp_path)` copies the sample project; `epub_source(tmp_path)` builds the small EPUB.

**Documentation:** update `requirements.md` (NFR-2 adds `python-dotenv`) and `design.md` §4 (`CacheFile.parameters`, `common/env.py`) in this phase.

**Exit criteria:** `uv run pytest` green; no code outside `common/` changed.

**Report:** the suggested commit message for this phase.

---

## 5. Phase 2: Story Generator without AI — DONE

**Goal:** the whole generator pipeline, using a fake stage runner, so the cache, validation, and chronicle behaviour are proven before any AI call exists.

**Modules** (design §5)

| Module | Content |
| --- | --- |
| `generator/cache.py` | load and validate `cache-*.yaml` (SG-26); write atomically (SG-25); a corrupt cache fails with a clear error and is not overwritten |
| `generator/stages.py` | `StageSpec` records for the three stages; prompt path resolution in one place (SG-24) |
| `generator/agent_runner.py` | the `StageRunner` protocol only. The protocol's result includes the model and the settings used, so the pipeline can log and cache them. The real OpenAI implementation is added in Phase 5. |
| `generator/validation.py` | the checks from design §5.6 (unique ids, length, zero first offset, non-decreasing offsets) |
| `generator/chronicle_builder.py` | builds the `Chronicle` from the request and the stage-3 payload; copies `story.id`, `character_name`, `max_post_length` from the request |
| `generator/pipeline.py` | request → source → stages (cache hit or AI call) → validation → chronicle write (last step); logs stage, cache hit or miss, model, and settings (SG-12) |
| `generator/cli.py` | argparse: `PROJECT_DIR`, `-v`; `--help` |

**Payload models** (design §5.3) are defined here so the cache schema exists: `ChapterAnalysis`, `StoryPlan`, `BlogGeneration`.

**Tests**

- `tests/generator/test_cache.py`: cache hit skips the stage (call count 0); cache miss calls and writes the cache, including `parameters`; invalid cache fails clearly and is kept (SG-26); a failed stage leaves no partial cache (SG-25).
- `tests/generator/test_validation.py`: each rule fails with the entry named; a failure writes no chronicle (ERR-3).
- `tests/generator/test_pipeline.py`: a full run with the fake stage runner produces a valid chronicle (acceptance 1 without AI); a second run with caches present makes zero AI calls; an empty entry list is accepted with a warning; the log file names the model and settings of each stage.
- `tests/generator/test_cli.py`: `--help` and `-v`.

**Documentation:**

- Update `requirements.md` §7.5 (cache file gets `parameters`) and SG-12 (log records model and settings).
- Update `design.md` §4.1 and §5.4.
- Root `README.md`: start the **User Manual** section with `mb-generate` (usage and options). Start the **Developer** section with the pytest command. Link the Developer section to `design.md` §11.

**Exit criteria:** `uv run pytest` green; a run on the sample project with the fake runner writes a `chronicle.yaml`. The Blogger check for this chronicle is in Phase 3.

**Review gate (before Phase 3):** the operator reviews what this phase changed in the output contract, the cache, and the logs. If the chronicle or design needs to change, the change is made here, before the Blogger is built.

**Review gate decisions (operator, recorded after the Phase 2 review):**

- Empty chronicle: not valid. `Chronicle` requires at least one entry, so the generator and the Blogger both refuse it. A test that needs an empty chronicle builds one directly from the model.
- Cache failure messages: each one starts with "This is a blocker", then names the file to delete and the stage to run again.
- `allowed_hours` and `max_posts_per_calendar_day`: not checked by the generator. They are passed to the AI in the prompt only, and the operator expects the AI to follow them. No code check.
- Plan and chronicle consistency (stage 2 plan against stage 3 entries): no check. Not needed.
- Stage 1 chunking: still open, to be decided in Phase 5 with the real prompts.
- Open to test later: the **threshold** for the stage 1 chunk size (or whatever limit is chosen). No value is fixed yet. Choose it after the first real runs in Phase 5, by comparing output quality and cost on a few sample sizes.
- Not verified by the operator: requirements and design text matching the code. This was accepted as a known gap, not checked.

**Report:** the suggested commit message for this phase.

---

## 6. Phase 3: Blogger core with a fake publisher — DONE

**Goal:** the complete publish logic (scheduling, ledger, time adjustment, retry, dry run, reset) tested without any platform.

**Modules** (design §6, §7.1)

| Module | Content |
| --- | --- |
| `publishing/base.py` | `Publisher` protocol, `PublishResult`, `HealthResult` |
| `publishing/dry_run.py` | `DryRunPublisher`: logs `DRY RUN would publish <entry_id>: <text>`; posts nothing |
| `blogger/config.py` | load and validate `project.yaml`; origin required for normal runs only; no credential check yet (added in Phase 4) |
| `blogger/ledger.py` | load, create, save; `get`, `mark_published`, `mark_failed`, `add_time_adjustment`, `reset` |
| `blogger/scheduler.py` | `due_time(effective_origin, entry)`, `next_entry(chronicle, ledger)` |
| `blogger/runner.py` | publish loop from design §6.2; `publish_with_retry` with injected sleep (5 s, 15 s); dry run from design §6.5 |
| `blogger/cli.py` | argparse: `PROJECT_DIR`, `-v`, `--dry-run`, `--testconn` (stub: prints "not yet implemented" and exits 1 until Phase 4), `--reset-ledger --yes`; mutual exclusion; exit codes |

**Tests**

- `tests/blogger/test_scheduler.py`: due-time arithmetic; `next_entry` respects chronicle order; time adjustment worked example from design §6.3.
- `tests/blogger/test_ledger.py`: round-trip save/load; absent entry is `unpublished`; `reset` clears fields and `time_adjustment` (BL-27); story-id mismatch.
- `tests/blogger/test_runner.py`:
  - early exit with exit 0 when nothing is due (CLI-7);
  - publishes in order, saves the ledger after each entry;
  - no burst: a late first entry does not make the second entry due in the same run;
  - `published` entries are never posted again (BL-8);
  - transient failure retried up to 3 times, with the injected sleep called with 5 s then 15 s;
  - permanent failure is not retried in the same run;
  - run stops after the first failure (BL-17) and exits 1 (ERR-4);
  - dry run posts nothing, writes nothing, does not require origin, and lists all entries.
- `tests/blogger/test_cli.py`:
  - `--help` lists every option (CLI-1);
  - `--reset-ledger` without `--yes` exits 2 and leaves the ledger unchanged;
  - `--dry-run` with `--reset-ledger` is refused;
  - `-v` enables verbose lines;
  - `--testconn` stub exits 1 with "not yet implemented";
  - **the chronicle from the Phase 2 sample run is accepted by `--dry-run`** (the cross-check, automated, using a fixture chronicle written by the Phase 2 pipeline test).

**Acceptance criteria covered:** 4 (no duplicates), 5 (catch-up in order), 6 (reset with `--yes`), 8 (dry run and tests never post).

**Exit criteria:** `uv run pytest` green. The dry run is verified by the CLI test with a fixture. No temporary entry point is added.

**Documentation:**

- Root `README.md` **User Manual**: add `mb-blog` (publish, `--dry-run`, `--reset-ledger --yes`, `-v`). State that `--testconn` is not available yet.
- Root `README.md` **Developer**: add how to run the dry run and how to run the tests by file and by name.
- Update `design.md` only if the build changed a decision.

**Report:** the suggested commit message for this phase.

---

## 7. Phase 4: Bluesky adapter and connectivity — DONE

**Goal:** the real Bluesky adapter behind the publisher interface, with `--testconn` working for real. Automated tests still use fakes.

**Modules** (design §6.7, §7.2, §7.3)

| Module | Content |
| --- | --- |
| `publishing/bluesky.py` | `BlueskyPublisher`: login once per run, `send_post`, `healthcheck` (login and profile fetch, no post), error translation to `PublishResult` |
| `publishing/factory.py` | `make_publisher(config, env)`: rejects non-Bluesky platforms; reads credentials from the environment (which includes `.env`) |
| `blogger/config.py` | adds the credential check: a normal run refuses to start if `BLUESKY_HANDLE` or `BLUESKY_APP_PASSWORD` is missing, naming the variable (BL-25) |
| `blogger/cli.py` | `--testconn` becomes real: no chronicle needed; prints redacted diagnostics; exits 1 if credentials are missing |

**Steps**

1. Read the installed `atproto` client to confirm its exception classes and error codes. Then finalise the permanent / transient mapping (design §14 item 7) and record it in `design.md`.
2. Implement the adapter and factory.
3. Implement the credential check and the real `--testconn` output, with password and token redaction (BL-26).
4. Add the **secrets check** (acceptance 9): an automated test scans the git-tracked example files and fixtures (`.env.example`, `test_data/`, `project.yaml` examples) for credential values and key-like strings. It also confirms that `.gitignore` covers `*.log` and `.env`.

**Tests**

- `tests/publishing/test_bluesky.py`: a fake client object standing in for atproto; each error class mapped to `permanent` or transient; a successful post returns the URI.
- `tests/publishing/test_factory.py`: unsupported platform refused with a clear message (BL-10); missing environment variable named in the error.
- `tests/blogger/test_cli.py`: `--testconn` works without a chronicle (acceptance 7), reports missing variables, and never prints secret values.
- `tests/test_secrets.py`: the secrets check from step 4.

**Exit criteria:** `uv run pytest` green, with no network calls in the test run.

**Documentation:**

- Root `README.md` **User Manual**: add `--testconn`. State that it is ready to run once a project is configured (`project.yaml` with the Bluesky entries and the credentials in the environment or `.env`), and link to `bluesky_how.md`.
- Root `README.md` **Developer**: add `--testconn` and the secrets test.
- Update `design.md` §14 item 7 with the finalised error mapping.

**[operator input]** Optional manual check: with a Bluesky test account set up from `bluesky_how.md`, run `uv run mb-blog <project> --testconn` once. The operator runs this outside the automated tests.

**Report:** the suggested commit message for this phase.

---

## 8. Phase 5: Real AI stages and hand-over — CLOSED (manual acceptance partly done by the operator)

**Goal:** the real Story Generator, prompt files, model and settings logging, and the end-to-end manual runs. Then the documentation hand-over.

**Status**

- Steps 1 to 4, the documentation hand-over, and the prompt review by the operator are done.
- A clean-up pass was done after Phase 5 (report: `code-cleanup-report.md`). It fixed a bug: the AI stages did not receive the schedule and writing style. The cache files made before the fix must be deleted before the manual runs.
- Every test has a docstring stating what it checks and what to look at when it fails (`tests/readme.md`).
- The first real publish run is done: the operator posted entry e-0001 to the Bluesky test account. The first attempt failed with "must be logged in"; that fix is item A1 in section 12.
- The other manual acceptance runs below are still for the operator to record.
- A real-life test script exists for the publishing run: `scripts/publish_until_done.py` (usage in the README User Manual).

**Development model:** `gpt-4o` is the only model used for development and testing. Other models in the requirements are not tested in this plan.

**[operator input]** Before the first real run:

- Confirm the OpenAI key is in `.env` (added in Phase 0) and that the budget for test runs is acceptable.
- Review the three prompt files. The agent drafts them in this phase, and the operator approves them before any real run. They set the character's voice and the rules for not inventing events.

**Steps**

1. `OpenAIStageRunner` in `generator/agent_runner.py`: builds the agent with `output_type` set to the stage model, runs it, and maps provider errors to `GenerationError` without printing secrets (NFR-5, SG-21).
2. **Model and settings logging.** For each AI call, the runner records to `generator.log` and to the cache file's `parameters`: the model name, every setting passed to the agent (for example temperature, maximum output tokens, reasoning options, and tool list), and the prompt file name with a short content hash. This makes results reproducible and comparable.
3. Write the three prompt files in `prompts/` (stage 1 with the chapter-splitting note from design §5.5, stage 2 with the `allowed_hours` soft hint, stage 3 with the voice and knowledge rules from requirements SG-15 to SG-18). Create `prompts/readme.md`. Operator review (above) before any real run.
4. Tests stay fake. Add one test that checks the real runner builds the agent with the right model, output type, and settings, with the SDK call itself mocked, and that the log and cache record the model and settings.

**Deferred, not in this plan's acceptance:** web research (`allow_research: true`). The `tools` parameter already exists in the runner, so the hosted web search tool can be added later. It is neither tested nor used in this phase.

**Manual acceptance (operator-run, not in CI)**

- Run `mb-generate` on `test_data/the_gift_of_the_magi/`. Expect a chronicle; the cache files appear. Run it again: no AI calls (acceptance 1).
- Run `mb-generate` on `test_data/the three musketeers/` (EPUB). Expect a chronicle.
- Edit one entry by hand, run `mb-blog --dry-run`, and see the edit (acceptance 2).
- Optional, with a Bluesky test account: publish one entry with a short origin, check the post, then `--reset-ledger --yes` (acceptance 3, 6).
- Real-life publish test, with a test account and `dry_run: false`: `uv run python scripts/publish_until_done.py <project>` runs until every entry is posted. Use a short origin or a short interval, and check each post on the service.

**Documentation hand-over** (per the `project-documentation` rule and README §8)

- Root `README.md` **User Manual** and **Developer** sections are complete for all commands and test runs.
- Replace `design.md` with a "Design" section in `README.md` that references the readmes of the sub-folders. Keep the detailed design text in the sub-folder readmes where it belongs.
- Update the README's "Immediate development objective" (it still says requirements and design are next).
- Update `requirements.md` for anything the build discovered that changed behaviour.

**Exit criteria:** `uv run pytest` green; the manual acceptance items recorded by the operator; documentation hand-over done.

**Report:** the suggested commit message for this phase.

---

## 9. Risks and open points

| Risk or point | Handling |
| --- | --- |
| Windows install issues with `openai-agents`, `atproto`, or `python-dotenv` | Phase 0 reports them before any code is written. |
| Permanent-error mapping depends on the atproto client's error types | Read the installed client in Phase 4 (step 1); record the mapping in `design.md`. |
| Stage 1 chunking on EPUB text may split badly if chapter headings differ | The single-chunk fallback is already the design; check the Musketeers EPUB in Phase 5 and adjust the regex if needed. |
| Real AI cost and output quality | Manual runs only; `gpt-4o` only; prompts approved by the operator before the first run; settings logged for each call. |
| Generator findings change the chronicle or design | Review gate after Phase 2, before the Blogger is built. |
| Scope creep into Phase 2 features (§2.2) | Reject any feature not in requirements §2.1 without a requirements change. |
| Stale README wording ("requirements next") | Fixed in Phase 5 hand-over. |
| `bluesky_how.md` describes only environment variables, not `.env` | Update it in Phase 4 to mention `.env` as an option. |

---

## 10. Requirements and design changes this plan requires

| Change | Document | Phase |
| --- | --- | --- |
| `python-dotenv` added to the dependencies | `requirements.md` NFR-2; `design.md` §2 | 1 |
| `common/env.py` added | `design.md` §3, §4 | 1 |
| `CacheFile.parameters` (settings used for the AI call) | `requirements.md` §7.5; `design.md` §4.1 | 1 (model), 2 (cache), 5 (values) |
| SG-12 log records the model and settings | `requirements.md` SG-12; `design.md` §4.3 | 2 |
| Finalised permanent / transient error mapping | `design.md` §14 item 7 | 4 |
| Web research deferred | `requirements.md` SG-22 (note only); `design.md` §14 item 9 | 5 |

---

## 11. How to run each phase

Each phase is started with an explicit request, for example: "execute phase 2 of work-plan.md". For each phase the agent:

1. Works directly from this plan, or sets up the hand-off with `/next-task <phase name>`.
2. Implements, writes the tests, updates the readmes, specs, and the README User Manual and Developer sections, and runs `uv run pytest`.
3. Reports the test result, the exit criteria status, any deviations from the design, and the suggested commit message. It does not start the next phase.

The phases above are closed. Their steps are kept as the record of how the code was built. Work after the cut follows section 12 instead.

---

## 12. Adjustments and new features (after the cut)

**The cut.** Initial development is Phases 0 to 5. Its last commit is `5a4b11b` ("Code cleanup, schedule fix, and test documentation"), pushed to `origin/dev`. The next push is the clean cut: it contains the Phase 5 hand-over as it stood and the adjustments below, and nothing after them is mixed into it. Tag the cut commit (for example `initial-development-complete`) if you want a named point to return to. The tag is not created yet.

**Rules for this section**

- Items are numbered `A1`, `A2`, and so on. They are not phases and do not change the phase tables.
- Each item has a status: `open`, `in progress`, or `done`.
- Each item follows the same rules as a phase: tests with the change, readmes updated in the same change, a suggested commit message, and no commit without a request.
- Each file keeps the line endings it already has. After a scripted edit, check `git diff --stat` for whole-file changes.

**Items**

| ID | Item | Status | Tests | Notes |
| --- | --- | --- | --- | --- |
| A1 | First post fails with "must be logged in": the login skipped the profile fetch, so the account DID was missing | done | `tests/publishing/test_bluesky.py` | Found in the first real run. The fake client now enforces the same rule as the SDK. |
| A2 | `verbose` setting in `project.yaml` (default `false`); when `true`, `mb-blog` logs debug lines as if `-v` were given | done | `tests/blogger/test_blog_cli.py` | Read by `mb-blog` only. The operator script does not use it. |
| A3 | `--delete-posts --yes`: deletes the post of each ledger entry, records `deleted_at` after each deletion, stops at the first rate-limit error (exit 1) | done | `tests/blogger/test_blog_cli.py`, `tests/publishing/test_bluesky.py` | Each deletion counts as a third of a post. The operator reruns the command the next day. Refused for `dry_run: true`. |
| A4 | `--reset-ledger --yes` refused (exit 1) while any post is still on the platform | done | `tests/blogger/test_blog_cli.py` | Stops a reset from forgetting post IDs, which would lead to reposting. |
| A5 | HTTP 429 is classed as a transient `rate_limited` error | done | `tests/publishing/test_bluesky.py` | |
| A6 | `scripts/publish_until_done.py` is a small helper only: it runs `mb-blog` until every entry is posted and has no settings of its own | done | none (scripts are not tested by design) | Not yet committed; added with the next push. |
| A7 | Run files are ignored by git: `test_data/**/publication-ledger.yaml` and `test_data/**/cache-*.yaml` (logs were already ignored) | done | none | Only untracked files are affected. See the known gaps below. |
| A8 | Long source files, for example the about 600-page EPUB in `test_data/the three musketeers/` | open | to be set by the task | Being planned in `next-task.md`. No implementation yet. |

**Known gaps (not yet items)**

- If an operator deletes a post by hand on Bluesky, the delete run stops at that entry. The operator then fixes the ledger by hand.
- `publication-ledger.yaml` and the `test_data` cache files were committed before A7. Their ignore rule does not stop them being tracked. To untrack them, run `git rm --cached` on each file in a separate, deliberate change.
- `test_data/the_gift_of_the_magi/chronicle.yaml` is generated by `mb-generate`, but it is story content and stays tracked.
