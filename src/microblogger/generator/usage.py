"""Expense tracking: one record per AI call in generation-usage.yaml (operator request).

The estimate uses the operator's price file, ongoing_blog/prices.yaml in the repository folder
(the working directory of the tools; SG-29, design §18.8). The estimate is a convenience; the
provider's invoice is the reference. A missing file, an invalid file (a warning) or a model
without a price gives no estimate (estimated_usd is null), so a missing price never blocks a run.
"""

import logging
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from microblogger.common.errors import MicroBloggerError
from microblogger.common.files import load_yaml, save_yaml_atomic
from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.common.models import ModelPrice, PriceFile, UsageFile, UsageRecord

log = logging.getLogger(f"{LOGGER_NAME}.generator")

# Relative to the working directory (the repository folder). A parameter everywhere, so the
# tests pass their own file and never read the operator's (as they never read .env).
PRICE_FILE = Path("ongoing_blog") / "prices.yaml"


def load_prices(path: Path | None = None) -> dict[str, ModelPrice]:
    """The prices of the price file, by model; empty when the file is missing or invalid."""
    path = PRICE_FILE if path is None else Path(path)
    if not path.is_file():
        return {}
    try:
        return load_yaml(path, PriceFile).models
    except MicroBloggerError as exc:
        log.warning("price file ignored, so no cost estimate: %s", exc)
        return {}


def estimate_usd(
    model: str, input_tokens: int, output_tokens: int, prices: Mapping[str, ModelPrice]
) -> float | None:
    """Estimated cost in USD of one call, or None when the model has no price."""
    price = prices.get(model)
    if price is None:
        return None
    cost = (
        input_tokens * price.input_per_million + output_tokens * price.output_per_million
    ) / 1_000_000
    return round(cost, 6)


def make_record(
    timestamp: datetime,
    part: int,
    stage: str,
    model: str,
    usage: dict[str, int],
    prices: Mapping[str, ModelPrice] | None = None,
) -> UsageRecord:
    """One usage record. prices: by model; None reads the price file."""
    prices = load_prices() if prices is None else prices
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
        estimated_usd=estimate_usd(model, input_tokens, output_tokens, prices),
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
