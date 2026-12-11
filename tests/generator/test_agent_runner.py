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
    """Checks that the agent for a stage is built with the right model, output type, settings,
    no tools, and the prompt file's text as its instructions.

    Expected: the model is gpt-4o, the output type is StoryPlan, temperature is TEMPERATURE,
    the tool list is empty (web research is deferred), and the result's payload is returned.
    If it fails: OpenAIStageRunner builds the agent differently from the design (see
    agent_runner.py).
    """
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


def test_temperature_is_not_sent_to_a_model_that_rejects_it(monkeypatch, canned_payloads):
    """Checks that a model outside the temperature-accepting family (GPT-6 Luna) gets no
    temperature setting, and that the saved record says None for it.

    Expected: agent.model_settings.temperature is None and parameters["temperature"] is None.
    If it fails: the call is sent with temperature, and the API refuses it with HTTP 400 (the
    Musketeers run of the GPT-6 models failed that way).
    """
    record: list = []
    _fake_run(monkeypatch, _payloads(canned_payloads), record)

    result = OpenAIStageRunner().run_stage(STAGES[1], "x", "gpt-6-luna")

    agent, _ = record[0]
    assert agent.model_settings.temperature is None
    assert result.parameters["temperature"] is None


def test_parameters_record_settings_prompt_name_and_hash(monkeypatch, canned_payloads):
    """Checks the record saved with each AI result: temperature, tools, prompt file name, and a
    12-character hash of the prompt text (so a changed prompt can be spotted later).

    Expected: those keys hold the expected values and the hash has 12 characters.
    If it fails: the record in run_stage() is incomplete, which weakens traceability (SG-12).
    """
    _fake_run(monkeypatch, _payloads(canned_payloads), [])

    result = OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")

    assert result.parameters["temperature"] == TEMPERATURE
    assert result.parameters["tools"] == []
    assert result.parameters["prompt_file"] == "chapter_analysis.md"
    assert len(result.parameters["prompt_sha256"]) == 12


def test_missing_api_key_stops_before_any_call(monkeypatch, canned_payloads):
    """Checks that without OPENAI_API_KEY the stage stops with a clear message before any call.

    Expected: GenerationError saying the key is not set, and no agent run.
    If it fails: the run would start an AI call with no key, or give an unclear error.
    """
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    record: list = []
    _fake_run(monkeypatch, _payloads(canned_payloads), record)

    with pytest.raises(GenerationError, match="OPENAI_API_KEY is not set"):
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")
    assert record == []


def test_authentication_error_is_readable_and_hides_the_provider_text(monkeypatch):
    """Checks that a rejected API key gives a readable message, and that the provider's text is
    never repeated (it could contain the key; NFR-5).

    Setup: the provider's error text contains a key-like string. Expected: a message about the
    rejected key, and that string is absent from the error.
    If it fails: provider text is passed through, so a secret could reach the logs.
    """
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
    """Checks that a rate-limit error from the provider is described as a rate or quota problem.

    Expected: GenerationError containing "rate limit or quota".
    If it fails: _provider_message() no longer maps RateLimitError, so the operator gets a
    generic message and may not know to wait.
    """
    def failing(agent, user_input, **kwargs):
        raise RateLimitError(message="slow down", response=httpx.Response(429, request=REQUEST), body=None)

    monkeypatch.setattr(agent_runner.Runner, "run_sync", staticmethod(failing))

    with pytest.raises(GenerationError, match="rate limit or quota"):
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")


def test_unrecognised_error_is_logged_with_its_class_and_message(monkeypatch, caplog):
    """Checks that an unknown SDK error is logged with its class name and message, so the cause
    shows in generator.log.

    Setup: the SDK raises ModelBehaviorError (for example, output that is not valid JSON).
    Expected: GenerationError naming ModelBehaviorError, and the log contains the SDK message.
    If it fails: unknown errors are hidden, which makes "why did stage 2 fail" hard to answer.
    """
    import logging

    def failing(agent, user_input, **kwargs):
        raise ModelBehaviorError("Invalid JSON when parsing model output for StoryPlan")

    monkeypatch.setattr(agent_runner.Runner, "run_sync", staticmethod(failing))

    with caplog.at_level(logging.ERROR), pytest.raises(GenerationError, match="ModelBehaviorError"):
        OpenAIStageRunner().run_stage(STAGES[1], "x", "gpt-4o")

    assert "ModelBehaviorError: Invalid JSON when parsing model output for StoryPlan" in caplog.text


def test_result_of_the_wrong_type_is_refused(monkeypatch):
    """Checks that when the AI returns something other than the expected model (here, plain
    text instead of ChapterAnalysis), the run stops with an error.

    Expected: GenerationError "not a ChapterAnalysis".
    If it fails: an unexpected payload is cached and passed on, and fails later and less clearly.
    """
    _fake_run(monkeypatch, {"microblogger-chapter_analysis": "just text"}, [])

    with pytest.raises(GenerationError, match="not a ChapterAnalysis"):
        OpenAIStageRunner().run_stage(STAGES[0], "x", "gpt-4o")


def test_missing_prompt_file_is_reported(monkeypatch, canned_payloads):
    """Checks that a stage whose prompt file is missing stops with a clear message, before any AI call.

    Expected: FileMissingError "prompt file not found".
    If it fails: the run would send an AI call with no instructions, or fail without a useful message.
    """
    _fake_run(monkeypatch, _payloads(canned_payloads), [])
    spec = replace(STAGES[0], prompt_file="no-such-prompt.md")

    with pytest.raises(FileMissingError, match="prompt file not found"):
        OpenAIStageRunner().run_stage(spec, "x", "gpt-4o")


def test_stage_output_schema_asks_for_the_project_duration_form():
    """Checks that the JSON schema sent to the AI asks for durations such as "12h", not ISO 8601.

    The model reads this schema. An ISO 8601 hint ("format": "duration") once made it return
    "PT1H", which the parser rejects.
    Expected: the schema has the project's pattern and no "format": "duration".
    If it fails: models.Duration's JSON schema was changed, so the AI will likely return the
    wrong duration form again.
    """
    schema = json.dumps(StoryPlan.model_json_schema())
    assert '"format": "duration"' not in schema
    assert r"^\\d+[smhd]$" in schema


@pytest.mark.parametrize("spec", STAGES, ids=lambda s: s.name)
def test_every_stage_has_a_non_empty_prompt_file(spec):
    """Checks that each stage's prompt file is in the prompts folder and is not empty.

    Expected: the file is in prompts/ and has text.
    If it fails: a stage points at a file that was moved, renamed, or emptied.
    """
    assert spec.prompt_path.parent == PROMPTS_DIR
    assert spec.prompt_path.read_text(encoding="utf-8").strip()


def test_pipeline_records_model_and_settings_in_cache_and_log(
    story_dir, monkeypatch, canned_payloads, caplog
):
    """Checks, end to end with the real runner (AI call mocked), that the model and settings
    are saved in the cache file and written to the log.

    Expected: cache-part-001-blog-generation.yaml has the model, prompt file and prompt hash, and the log
    says "model gpt-4o" and shows the temperature.
    If it fails: the traceability record (SG-12) is lost somewhere between the runner and the
    pipeline.
    """
    import logging

    _fake_run(monkeypatch, _payloads(canned_payloads), [])

    with caplog.at_level(logging.INFO):
        run_generator(story_dir, OpenAIStageRunner(), now=lambda: NOW)

    cache = (story_dir / "cache-part-001-blog-generation.yaml").read_text(encoding="utf-8")
    assert "model: gpt-4o" in cache
    assert "prompt_file: blog_generation.md" in cache
    assert "prompt_sha256" in cache
    assert "model gpt-4o" in caplog.text
    assert "temperature" in caplog.text
