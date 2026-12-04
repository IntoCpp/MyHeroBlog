"""OpenAIStageRunner tests. The SDK call is mocked: no test reaches OpenAI."""

import json
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from agents.exceptions import ModelBehaviorError
from openai import AuthenticationError, RateLimitError

from microblogger.common.errors import FileMissingError, GenerationError
from microblogger.generator import agent_runner
from microblogger.generator.agent_runner import TEMPERATURE, OpenAIStageRunner
from microblogger.generator.pipeline import run_generator
from microblogger.generator.stages import PROMPTS_DIR, STAGES, StoryPlan

FAKE_KEY = "sk-test-fake-key-0000000000000000"
NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
REQUEST = httpx.Request("POST", "https://api.openai.com/v1/responses")


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)


def _fake_run(monkeypatch, payloads_by_agent: dict, record: list):
    def fake_run_sync(agent, user_input, **kwargs):
        record.append((agent, user_input))
        return SimpleNamespace(final_output=payloads_by_agent[agent.name])

    monkeypatch.setattr(agent_runner.Runner, "run_sync", staticmethod(fake_run_sync))


def _payloads(canned_payloads):
    return {f"microblogger-{name}": payload for name, payload in canned_payloads.items()}


def test_agent_is_built_with_model_output_type_and_settings(monkeypatch, canned_payloads):
    record: list = []
    _fake_run(monkeypatch, _payloads(canned_payloads), record)
    spec = STAGES[1]

    result = OpenAIStageRunner().run_stage(spec, "the input", "gpt-4o")

    agent, user_input = record[0]
    assert agent.model == "gpt-4o"
    assert agent.output_type is spec.payload_model
    assert agent.model_settings.temperature == TEMPERATURE
    assert agent.tools == []
    assert "Stage 2: story planning" in agent.instructions
    assert user_input == "the input"
    assert result.model == "gpt-4o"
    assert result.payload == canned_payloads["story_planning"]


def test_parameters_record_settings_prompt_name_and_hash(monkeypatch, canned_payloads):
    _fake_run(monkeypatch, _payloads(canned_payloads), [])

    result = OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")

    assert result.parameters["temperature"] == TEMPERATURE
    assert result.parameters["tools"] == []
    assert result.parameters["prompt_file"] == "chapter_analysis.md"
    assert len(result.parameters["prompt_sha256"]) == 12


def test_missing_api_key_stops_before_any_call(monkeypatch, canned_payloads):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    record: list = []
    _fake_run(monkeypatch, _payloads(canned_payloads), record)

    with pytest.raises(GenerationError, match="OPENAI_API_KEY is not set"):
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")
    assert record == []


def test_authentication_error_is_readable_and_hides_the_provider_text(monkeypatch):
    leaked = "sk-leaked-provider-text-0000000000"

    def failing(agent, user_input, **kwargs):
        raise AuthenticationError(
            message=f"Incorrect API key provided: {leaked}",
            response=httpx.Response(401, request=REQUEST),
            body=None,
        )

    monkeypatch.setattr(agent_runner.Runner, "run_sync", staticmethod(failing))

    with pytest.raises(GenerationError) as excinfo:
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")

    assert "rejected the API key" in str(excinfo.value)
    assert leaked not in str(excinfo.value)


def test_rate_limit_is_reported_as_a_quota_problem(monkeypatch):
    def failing(agent, user_input, **kwargs):
        raise RateLimitError(message="slow down", response=httpx.Response(429, request=REQUEST), body=None)

    monkeypatch.setattr(agent_runner.Runner, "run_sync", staticmethod(failing))

    with pytest.raises(GenerationError, match="rate limit or quota"):
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")


def test_unrecognised_error_is_logged_with_its_class_and_message(monkeypatch, caplog):
    import logging

    def failing(agent, user_input, **kwargs):
        raise ModelBehaviorError("Invalid JSON when parsing model output for StoryPlan")

    monkeypatch.setattr(agent_runner.Runner, "run_sync", staticmethod(failing))

    with caplog.at_level(logging.ERROR), pytest.raises(GenerationError, match="ModelBehaviorError"):
        OpenAIStageRunner().run_stage(STAGES[1], "x", "gpt-4o")

    assert "ModelBehaviorError: Invalid JSON when parsing model output for StoryPlan" in caplog.text


def test_result_of_the_wrong_type_is_refused(monkeypatch):
    _fake_run(monkeypatch, {"microblogger-chapter_analysis": "just text"}, [])

    with pytest.raises(GenerationError, match="not a ChapterAnalysis"):
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")


def test_missing_prompt_file_is_reported(monkeypatch, canned_payloads):
    _fake_run(monkeypatch, _payloads(canned_payloads), [])
    spec = replace(STAGES[0], prompt_file="no-such-prompt.md")

    with pytest.raises(FileMissingError, match="prompt file not found"):
        OpenAIStageRunner().run_stage(spec, "x", "gpt-4o")


def test_stage_output_schema_asks_for_the_project_duration_form():
    # The model reads this schema. An ISO 8601 hint ("format": "duration") made it return "PT1H".
    schema = json.dumps(StoryPlan.model_json_schema())
    assert '"format": "duration"' not in schema
    assert r"^\\d+[smhd]$" in schema


@pytest.mark.parametrize("spec", STAGES, ids=lambda s: s.name)
def test_every_stage_has_a_non_empty_prompt_file(spec):
    assert spec.prompt_path.parent == PROMPTS_DIR
    assert spec.prompt_path.read_text(encoding="utf-8").strip()


def test_pipeline_records_model_and_settings_in_cache_and_log(
    project_dir, monkeypatch, canned_payloads, caplog
):
    import logging

    _fake_run(monkeypatch, _payloads(canned_payloads), [])

    with caplog.at_level(logging.INFO):
        run_generator(project_dir, OpenAIStageRunner(), now=lambda: NOW)

    cache = (project_dir / "cache-blog-generation.yaml").read_text(encoding="utf-8")
    assert "model: gpt-4o" in cache
    assert "prompt_file: blog_generation.md" in cache
    assert "prompt_sha256" in cache
    assert "model gpt-4o" in caplog.text
    assert "temperature" in caplog.text
