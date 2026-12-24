"""Expense tracking: generation-usage.yaml and the estimate (operator request)."""

from dataclasses import replace
from datetime import datetime, timezone

import pytest

from microblogger.common.files import load_yaml
from microblogger.common.models import UsageFile
from microblogger.generator.pipeline import run_generator
from microblogger.generator.usage import (
    append_usage,
    estimate_usd,
    load_prices,
    make_record,
    totals,
)

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
ONE_CALL = {"requests": 1, "input_tokens": 1000, "output_tokens": 100}


GPT_4O = "schema_version: 1\nmodels:\n  gpt-4o: { input_per_million: 2.50, output_per_million: 10.00 }\n"


@pytest.fixture
def prices(isolated_prices):
    """A price file with gpt-4o at the default path of the tests."""
    isolated_prices.parent.mkdir(parents=True, exist_ok=True)
    isolated_prices.write_text(GPT_4O, encoding="utf-8")
    return isolated_prices


class UsageRunner:
    """Wraps the fake runner and adds the token counts a real call would report."""

    def __init__(self, inner):
        self.inner = inner

    def run_stage(self, spec, user_input, model):
        result = self.inner.run_stage(spec, user_input, model)
        return replace(result, usage=dict(ONE_CALL))


def test_estimate_uses_the_price_of_the_model(prices):
    """Checks the estimate with the price file (SG-29): gpt-4o at 2.50 USD per million input
    tokens, 10.00 per million output.

    Expected: 1000 input and 100 output tokens cost 0.0035 USD.
    If it fails: the price table or the arithmetic is wrong, and the operator's reconciliation
    would not match.
    """
    assert estimate_usd("gpt-4o", 1000, 100, load_prices()) == 0.0035


def test_model_without_a_price_has_no_estimate(prices):
    """Checks that a model missing from the price file gives no estimate instead of a wrong one.

    Expected: None, so the run still works and the log says the estimate is unknown.
    If it fails: an unknown model would be priced at a guess.
    """
    assert estimate_usd("some-new-model", 1000, 100, load_prices()) is None


def test_missing_or_invalid_price_file_gives_no_estimate(isolated_prices, caplog):
    """Checks SG-29: without a price file, or with an invalid one, there is no estimate and no
    error; an invalid file is reported with a warning.

    If it fails: a broken price file would stop mb-generate, which must never happen for an
    estimate.
    """
    assert load_prices() == {}
    isolated_prices.parent.mkdir(parents=True, exist_ok=True)
    isolated_prices.write_text("schema_version: 1\nmodels: [1, 2]\n", encoding="utf-8")
    assert load_prices() == {}
    assert "price file ignored" in caplog.text


def test_run_records_one_usage_line_per_ai_call(story_dir, fake_runner, prices):
    """Checks that every AI call of a run is written to generation-usage.yaml.

    Setup: a one-part story, three AI calls. Expected: three records, one per stage, with the
    tokens reported and the estimated cost; the run returns the same records.
    If it fails: money spent on the AI is not traceable, which the operator asked for.
    """
    result = run_generator(story_dir, UsageRunner(fake_runner), now=lambda: NOW)

    usage = load_yaml(story_dir / "generation-usage.yaml", UsageFile)
    assert [record.stage for record in usage.records] == [
        "chapter_analysis",
        "story_planning",
        "blog_generation",
    ]
    assert all(record.part == 1 and record.input_tokens == 1000 for record in usage.records)
    assert usage.records[0].estimated_usd == 0.0035
    assert len(result.usage) == 3


def test_cached_stages_add_no_usage_line(story_dir, make_runner):
    """Checks that a stage read from its cache adds no usage line, since no call was made.

    Expected: no generation-usage.yaml after a run that only read caches.
    If it fails: the log would count calls that never happened.
    """
    run_generator(story_dir, make_runner(), now=lambda: NOW)

    assert not (story_dir / "generation-usage.yaml").exists()


def test_totals_add_the_calls_and_mark_an_unknown_estimate(prices):
    """Checks the end-of-run totals.

    Expected: requests, tokens and cost are summed; one call without a price makes the total cost
    unknown rather than a partial sum.
    If it fails: the printed total would be wrong.
    """
    known = make_record(NOW, 1, "chapter_analysis", "gpt-4o", dict(ONE_CALL))
    unknown = make_record(NOW, 1, "blog_generation", "some-new-model", dict(ONE_CALL))

    assert totals([known, known])["requests"] == 2
    assert totals([known, known])["input_tokens"] == 2000
    assert totals([known, known])["estimated_usd"] == 0.007
    assert totals([known, unknown])["estimated_usd"] is None


def test_usage_file_is_created_then_extended(tmp_path):
    """Checks that the usage file is created by the first record and extended by the next.

    Expected: two records in the file after two appends.
    If it fails: the second call overwrites the first record.
    """
    path = tmp_path / "generation-usage.yaml"
    record = make_record(NOW, 1, "chapter_analysis", "gpt-4o", dict(ONE_CALL))

    append_usage(path, record)
    append_usage(path, record)

    assert len(load_yaml(path, UsageFile).records) == 2
