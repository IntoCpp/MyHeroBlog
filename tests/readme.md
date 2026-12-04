# tests

Automated tests for both utilities, run with pytest. No test calls a live service: Bluesky and OpenAI are always faked.

Run all tests from the project root:

```powershell
uv run pytest
```

Sub-folders (`common/`, `generator/`, `blogger/`, `publishing/`) hold the test modules for the matching package. They have no readme of their own, by the project documentation rule.

Test data lives in [test_data/](../test_data/readme.md).

Current status (Phase 4): the shared foundation tests (`common/`), the generator tests (`generator/`), the blogger tests (`blogger/`: scheduler, ledger, runner, config, CLI), the publishing tests (`publishing/`: the Bluesky adapter with a fake client, and the factory), the secrets check (`test_secrets.py`), and the smoke test (`test_smoke.py`). No test reaches the network. The shared fixtures in `conftest.py` are the project-folder copy, the EPUB builder, `FakeStageRunner` with canned stage payloads, and an autouse fixture that removes logging handlers after each test.

Test modules have unique file names across folders (for example the generator CLI tests are `generator/test_cli.py` and the Blogger CLI tests are `blogger/test_blog_cli.py`), because the sub-folders have no `__init__.py`. Give any new test module a name that no other folder uses.

The fakes shared by the tests live in `conftest.py`: `FakeStageRunner` (generator, no AI call) and `FakePublisher` (Blogger, scripted results). `FakeClock` sets the time, so no test waits.
