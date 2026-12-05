# Code clean-up report

Review and clean-up of the `microblogger` package (`src/microblogger/`). The tests were extended but no existing test was changed.

## Main issues found

- **Bug: the AI did not receive the schedule.** The story-planning stage is asked to space posts "at the requested frequency", but the frequency, the posts-per-day cap, the allowed hours, and the timezone were never sent to it.
- **Bug: the AI did not receive the writing style.** The post-writing stage is asked to use the writing style from the request, but it was never sent.
- The same small pieces of logic were written out in two or three places:
  - cleaning up validation messages
  - masking secrets
  - building the real publisher in `mb-blog`
- One log line showed the time adjustment as `0:05:00` instead of the project's own form (`5m`).
- Cache error messages could include Pydantic's `Value error,` prefix; all other messages strip it.
- A few long functions mixed several checks (chronicle rules, generator start-up).
- Minor style points: lines over 100 characters, some missing type hints, older Python forms, and a parameter that shadowed a function name.

## Improvements made

- Both bugs fixed. Every AI stage now gets the writing style and the full schedule.
- The repeated logic now lives in one place:
  - validation messages: `common/files.py`
  - secret masking: `common/logging_setup.py`
  - the real publisher: one helper in `blogger/cli.py`
- Chronicle rule checks split into three small, named checks.
- Generator start-up (load and check the request) moved into its own step.
- Time adjustment now logged as a duration (`5m`).
- Type hints completed where missing, and newer Python forms used where they read better.
- `ruff` added as the project's linter. Its settings are in `pyproject.toml`, and the README explains how to run it.
- Documentation updated: the root README (test count, linter, technology table) and the `common`, `blogger`, and `generator` readmes.

## Message wording changes

- `published e-0001 at ...; time adjustment is now 5m` (was `0:05:00`).
- Invalid cache payload messages no longer start the reason with `Value error,`.

## Performance

- No real bottlenecks found. Run time is dominated by AI and network calls.
- No optimizations made, on purpose: anything found would only save microseconds and make the code less clear.

## Tests and validation

- Before: 211 tests passed.
- After: 215 tests passed (`uv run pytest`).
- Linter: `uv run ruff check` reports no problems.
- New tests:
  - Every AI stage receives the schedule and the writing style.
  - The time adjustment is logged as a duration.
  - Cache error messages have no `Value error,` prefix.
  - An entry that failed permanently, then set back to `unpublished` by hand, is retried. This protects existing behavior.

## Action needed before the manual acceptance runs

- **Delete `cache-story-planning.yaml` and `cache-blog-generation.yaml`** in `test_data/the_gift_of_the_magi/`. They were made before the fix, without the schedule and the writing style. Keep `cache-chapter-analysis.yaml` if you like; stage 1 changed little.

## Not done, on purpose (recommendations)

- **Linting the tests.** 28 small findings (mostly long lines and import order). Fixing them means editing existing tests, so the tests are excluded from the linter for now.
- **Automatic code formatting (`ruff format`).** Not turned on: it would rewrite many lines for little gain.
- **Type checker (`mypy`).** Not added; only the linter was approved.
- **Reading the source when every stage is cached.** The source document is still read even when all three caches exist. Skipping it would change which errors appear, so it was left as is.
- **Start-up code shared by the two tools.** About 15 lines are similar in `mb-generate` and `mb-blog`. A shared helper would add a layer for little benefit.
- **Credential check runs twice.** It runs once in `mb-blog` and again when the publisher is created. Harmless, and each check is tested on its own.
- **`work-plan.md` is out of date** (as you noted). It was not in scope.

## Suggested commit message

`Code clean-up: send schedule and writing style to the AI stages, remove duplication, add ruff`
