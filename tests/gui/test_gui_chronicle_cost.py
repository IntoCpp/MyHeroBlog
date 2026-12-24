from datetime import UTC, datetime, timedelta
from pathlib import Path

from gui_data import NOW

from microblogger.common.models import ModelPrice, UsageFile, UsageRecord
from microblogger.gui import cost


def test_chronicle_due_times_with_adjustment_and_tried_origin(project_dir: Path) -> None:
    """The chronicle's Due column is origin + time adjustment, or a tried origin (GUI-17).

    Expected: Due times shifted by one hour; a tried origin replaces the configured one.
    If it fails: views/chronicle.py rows.
    """
    from microblogger.gui import status
    from microblogger.gui.views import chronicle

    snap = status.load_snapshot(project_dir)
    snap.ledger.add_time_adjustment(timedelta(hours=1))
    due = {r["entry"]: r["due"] for r in chronicle.rows(snap, lambda m: m)}
    assert due["e-0002"] == datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
    tried = chronicle.rows(snap, lambda m: m, datetime(2027, 1, 1, tzinfo=UTC))
    tried_due = {r["entry"]: r["due"] for r in tried}
    assert tried_due["e-0002"] == datetime(2027, 1, 1, 13, 0, tzinfo=UTC)


def _usage() -> UsageFile:
    def record(model: str, i: int, o: int, part: int = 1) -> UsageRecord:
        return UsageRecord(timestamp=NOW, part=part, stage="s", model=model, requests=1,
                           input_tokens=i, output_tokens=o)

    return UsageFile(schema_version=1, records=[
        record("m1", 1_000_000, 0), record("m1", 0, 1_000_000, 2), record("m2", 10, 10),
    ])


def test_cost_summary_at_current_prices(tmp_path: Path) -> None:
    """Cost totals use the current prices; a price edit changes them; unpriced models are listed.

    Expected: 3.0 then 4.0 USD; m2 unpriced.
    If it fails: cost.summarize / save_price.
    """
    prices = tmp_path / "prices.yaml"
    cost.save_price("m1", ModelPrice(input_per_million=1.0, output_per_million=2.0), prices)
    summary = cost.summarize(_usage(), cost.read_prices(prices))
    assert summary.parts == 2 and summary.tokens == 2_000_020
    assert summary.usd == 3.0 and summary.unpriced == ["m2"]
    cost.save_price("m1", ModelPrice(input_per_million=2.0, output_per_million=2.0), prices)
    assert cost.summarize(_usage(), cost.read_prices(prices)).usd == 4.0


def test_cost_without_usage_or_prices(tmp_path: Path) -> None:
    """No usage file and no price file give zero tokens and no estimate.

    Expected: 0 tokens, usd None.
    If it fails: cost.summarize.
    """
    summary = cost.summarize(None, cost.read_prices(tmp_path / "none.yaml"))
    assert summary.tokens == 0 and summary.usd is None
