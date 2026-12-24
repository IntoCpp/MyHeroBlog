# tests

Automated tests for both utilities, run with pytest. A normal run calls no live service: Bluesky and OpenAI are always faked, and the operator's `.env` is never read (the autouse fixture `isolated_environment` in `conftest.py` blocks it and sets fake credentials for the test accounts). The one exception is `live/` (below), which runs only on request.

Run all tests from the project root:

```powershell
uv run pytest
```

Sub-folders (`common/`, `generator/`, `blogger/`, `publishing/`, `gui/`) hold the test modules for the matching package. They have no readme of their own, by the project documentation rule.

**Live tests (`live/`, MC-34).** `live/test_live_bluesky.py` uses the two test accounts (`BLUESKY_HANDLE_FOR_TES_A` and `..._TES_B`, read from `.env`): A posts with a mention of B; B follows, likes, replies, quotes, reposts and unfollows; then every record the test made is deleted. It is marked `live` and `pyproject.toml` adds `-m 'not live'` to every run, so it runs only with `uv run pytest -m live`. Run it only after a change to the publishing or Blogger code, so Bluesky does not flag the accounts. It is skipped when the credentials are not set. Never point it at another account.

Test data lives in `tests/fixtures/`, a copy of the sample inputs. The tests never read [test_data/](../test_data/readme.md). That folder holds the manual trial runs, and a run there cannot change a test result.

Current status (Phase 4): the shared foundation tests (`common/`), the generator tests (`generator/`), the blogger tests (`blogger/`: scheduler, ledger, runner, config, CLI), the publishing tests (`publishing/`: the Bluesky adapter with a fake client, and the factory), the secrets check (`test_secrets.py`), and the smoke test (`test_smoke.py`). No test reaches the network. The shared fixtures in `conftest.py` are the project-folder copy, the EPUB builder, `FakeStageRunner` with canned stage payloads, and an autouse fixture that removes logging handlers after each test.

Every test has a docstring in three parts: what it checks, the expected result, and where to look if it fails. A failing test should show its cause from the test name and the docstring alone.

Test modules have unique file names across folders (for example the generator CLI tests are `generator/test_cli.py` and the Blogger CLI tests are `blogger/test_blog_cli.py`), because the sub-folders have no `__init__.py`. Give any new test module a name that no other folder uses.

The batch feature has its own modules: `tests/generator/test_batching.py` (cutting the source), `test_parts.py` (multi-part runs, resume, `--redo-from`, hand edits, the mixed-settings guard, orphan chronicles, the repair of a part written to the chronicle but not recorded in the progress), `test_usage.py` (the usage log and the estimate), and `tests/blogger/test_auto_continue.py` (auto-continue on, off, and after a generator failure).

Revision 5 added `tests/common/test_project_writer.py` (comments, quotes and line endings kept), `test_template.py` (the template loads and documents every key), `test_lock.py` (lock, stale takeover, injected process and boot checks), `tests/blogger/test_step.py` (step results and the lock), and `test_import_rule.py` (no core module imports `microblogger.gui`, GUI-34). Catch-up is in `test_scheduler.py` and `test_runner.py`; the autouse fixture `isolated_prices` points the price file at a missing path.

The Project Manager's tests are in `gui/` (task B, GUI-35): `test_gui_store.py`, `test_gui_status.py` (the status rules of design §17.4 and the overview values), `test_gui_chronicle_cost.py` (due times for another origin, cost), `test_gui_logs.py` (levels, acknowledged positions, grouping, rotation), `test_gui_forms.py` (form to `project.yaml` mapping, help texts, warnings, name check), `test_gui_runner.py` (step results, lock, refusals; the subprocess call is a fake, so no process runs) and `test_gui_views.py` (a few page flows with NiceGUI's simulated user, no browser). `gui/gui_data.py` holds their shared values and fixtures (a sub-folder `conftest.py` would clash with the top one). Async tests use the anyio pytest plugin (`@pytest.mark.anyio`). The simulated user retries its checks with short internal waits; no test reads the wall clock.

The fakes shared by the tests live in `conftest.py`: `FakeStageRunner` (generator, no AI call) and `FakePublisher` (Blogger, scripted results). `FakeClock` sets the time, so no test waits.

---

## Design details (moved from design.md in Phase 5)

### 11. Testing design

Principles: pytest only (T-1), no live services (T-7), no posting (T-4), no real waits (T-5).

Fixtures (`tests/conftest.py`):

- `project_dir(tmp_path)`: copies `tests/fixtures/the_gift_of_the_magi/` into `tmp_path` so tests never modify the fixture.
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
| `--delete-posts --yes`: deletes every post of the account (also posts unknown to the ledger), is not stopped by a post deleted by hand, records each deletion, stops at a rate limit, resumes, deletes nothing when the account cannot be listed, refused in a dry-run project; reset refused while posts remain; deleted posts are not reposted. The Bluesky listing is paged (`tests/publishing/test_bluesky.py`) | `tests/blogger/test_blog_cli.py` |
| Bluesky delete and HTTP 429 as a transient rate limit | `tests/publishing/test_bluesky.py` |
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
| Story mode against the characters; revision-3 `project.yaml` refused with a hint; credentials of every character | `tests/blogger/test_multi_character_publishing.py`, `test_config.py`, `tests/common/test_account_config.py` |
| Rendered text: SM prefix, MM mention links, links removed from the end, cut with "…" | `tests/blogger/test_multi_character_publishing.py` |
| Which entries are published: removed character, posts only outside MM | `tests/blogger/test_multi_character_publishing.py` |
| MM publishing: each kind on its character's account, reply root, quote, CID in the ledger; missing target is permanent | `tests/blogger/test_multi_character_publishing.py` |
| `--delete-posts` in MM: story likes, reposts and follows removed, others kept | `tests/blogger/test_multi_character_publishing.py` |
| Held-back entries | `tests/blogger/test_scheduler.py` |
| Short log: one line when idle, header before the first real line | `tests/blogger/test_blog_cli.py` |
| Reactions: knowledge rule, thread of 3, mention likes, missing follows, unfollow and follow again, timing window, repeatable, regeneration focus, follow before the first reaction | `tests/generator/test_interactions.py` |
| MM generation: stage 4 only in MM, a part with reactions and follows, a character joining, a changed mode refused, regeneration by label | `tests/generator/test_multi_character_generation.py` |
| Real Bluesky between the two test accounts (opt-in) | `tests/live/test_live_bluesky.py` |

Not tested (to avoid trivial tests): plain getters or setters, and dataclass construction.

Test count is not a goal. The table above is the minimum.

---

