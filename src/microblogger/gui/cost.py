"""The Cost view's figures (requirements GUI-32, SG-29; design §18.8).

Tokens come from generation-usage.yaml; the estimate uses the current prices of the price file,
so a price edit updates the view. A model without a price shows no estimate.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

from microblogger.common.files import write_text_atomic
from microblogger.common.models import ModelPrice, PriceFile, UsageFile
from microblogger.generator.usage import PRICE_FILE, estimate_usd, load_prices

NOTE = "Estimate at your prices; your provider's invoice is the reference."


@dataclass
class ModelCost:
    model: str
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    usd: float | None = None  # None when the model has no price

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class CostSummary:
    models: list[ModelCost]
    parts: int

    @property
    def tokens(self) -> int:
        return sum(m.tokens for m in self.models)

    @property
    def usd(self) -> float | None:
        """The total of the priced models; None when no model has a price."""
        priced = [m.usd for m in self.models if m.usd is not None]
        return round(sum(priced), 6) if priced else None

    @property
    def unpriced(self) -> list[str]:
        return [m.model for m in self.models if m.usd is None]


def summarize(usage: UsageFile | None, prices: dict[str, ModelPrice]) -> CostSummary:
    by_model: dict[str, ModelCost] = {}
    parts: set[int] = set()
    for record in usage.records if usage else []:
        cost = by_model.setdefault(record.model, ModelCost(record.model))
        cost.requests += record.requests
        cost.input_tokens += record.input_tokens
        cost.output_tokens += record.output_tokens
        parts.add(record.part)
    for cost in by_model.values():
        cost.usd = estimate_usd(cost.model, cost.input_tokens, cost.output_tokens, prices)
    return CostSummary(sorted(by_model.values(), key=lambda m: m.model), len(parts))


def read_prices(path: Path = PRICE_FILE) -> dict[str, ModelPrice]:
    return load_prices(path)


def save_price(model: str, price: ModelPrice, path: Path = PRICE_FILE) -> None:
    """Set one model's price in the price file (created when missing)."""
    path = Path(path)
    prices = dict(load_prices(path))
    prices[model] = price
    data = PriceFile(schema_version=1, models=prices).model_dump(mode="json")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, yaml.safe_dump(data, sort_keys=False))
