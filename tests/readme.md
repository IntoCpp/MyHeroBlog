# tests

Automated tests for both utilities, run with pytest. No test calls a live service: Bluesky and OpenAI are always faked.

Run all tests from the project root:

```powershell
uv run pytest
```

Sub-folders (`common/`, `generator/`, `blogger/`, `publishing/`) hold the test modules for the matching package. They have no readme of their own, by the project documentation rule.

Test data lives in [test_data/](../test_data/readme.md).

Current status (Phase 2): the shared foundation tests (`common/`), the generator tests (`generator/`: cache, validation, pipeline, CLI), and the smoke test (`test_smoke.py`). The shared fixtures in `conftest.py` are the project-folder copy, the EPUB builder, `FakeStageRunner` with canned stage payloads, and an autouse fixture that removes logging handlers after each test.

Test modules are named uniquely across folders (for example `test_cli.py` is only in `generator/`), because the sub-folders have no `__init__.py`.
