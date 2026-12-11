"""Expense tracking: one record per AI call in generation-usage.yaml (operator request).

The estimate uses the price table below. The table is a convenience for the operator; the
provider's invoice is the reference. A model that is not in the table gets no estimate
(estimated_usd is null), so a missing price never blocks a run.
"""

from datetime import datetime
from pathlib import Path

from microblogger.common.files import load_yaml, save_yaml_atomic
from microblogger.common.models import UsageFile, UsageRecord

# USD per 1 million tokens, as (input, output). Estimates only: check against the provider's
# current price list. Last checked for this table: not yet verified (update when checked).
PRICES_PER_MILLION_TOKENS: dict[str, tuple[float, float]] = {
    "gpt-4o": (2.50, 10.00),
}


def estimate_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Estimated cost in USD of one call, or None when the model has no price in the table."""
    price = PRICES_PER_MILLION_TOKENS.get(model)
    if price is None:
        return None
    input_price, output_price = price
    cost = (input_tokens * input_price + output_tokens * output_price) / 1_000_000
    return round(cost, 6)


def make_record(
    timestamp: datetime, part: int, stage: str, model: str, usage: dict[str, int]
) -> UsageRecord:
    input_tokens = usage.get("input_tokens", 0)
    output_tokens = usage.get("output_tokens", 0)
    return UsageRecord(
        timestamp=timestamp,
        part=part,
        stage=stage,
        model=model,
        requests=usage.get("requests", 0),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_usd=estimate_usd(model, input_tokens, output_tokens),
    )


def append_usage(path: Path, record: UsageRecord) -> None:
    """Add one record to generation-usage.yaml (created if missing), written atomically."""
    usage = load_yaml(path, UsageFile) if path.is_file() else UsageFile(schema_version=1)
    usage.records.append(record)
    save_yaml_atomic(path, usage)


def totals(records: list[UsageRecord]) -> dict[str, float | int | None]:
    """Sums for the end-of-run line. estimated_usd is None if any call has no estimate."""
    estimates = [record.estimated_usd for record in records]
    usd = None if any(value is None for value in estimates) else round(sum(estimates), 6)
    return {
        "requests": sum(record.requests for record in records),
        "input_tokens": sum(record.input_tokens for record in records),
        "output_tokens": sum(record.output_tokens for record in records),
        "estimated_usd": usd if records else 0.0,
    }
