# tests

Automated tests for both utilities, run with pytest. No test calls a live service: Bluesky and OpenAI are always faked.

Run all tests from the project root:

```powershell
uv run pytest
```

Sub-folders (`common/`, `generator/`, `blogger/`, `publishing/`) hold the test modules for the matching package. They have no readme of their own, by the project documentation rule.

Test data lives in [test_data/](../test_data/readme.md).

Phase 0 status: smoke test only (`test_smoke.py`).
