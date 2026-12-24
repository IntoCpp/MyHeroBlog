"""The cost view (GUI-32): tokens and estimated USD per project and model; prices editable."""

from nicegui import ui

from microblogger.common.models import ModelPrice
from microblogger.gui import cost, status
from microblogger.gui.views.context import Manager


def render(manager: Manager, entry) -> None:
    snap = status.load_snapshot(entry.path)
    price_path = manager.repo / "ongoing_blog" / "prices.yaml"
    prices = cost.read_prices(price_path)
    summary = cost.summarize(snap.usage, prices)
    ui.label("Cost").classes("text-xl")
    ui.label(cost.NOTE).classes("text-grey-7")
    total = f"${summary.usd:.4f}" if summary.usd is not None else "no estimate"
    ui.label(f"{summary.parts} part(s), {summary.tokens:,} tokens, {total}")
    for model in summary.models:
        price = prices.get(model.model)
        with ui.card().classes("w-full"):
            usd = f"${model.usd:.4f}" if model.usd is not None else "no price"
            ui.label(
                f"{model.model}: {model.requests} request(s), {model.input_tokens:,} in, "
                f"{model.output_tokens:,} out: {usd}"
            )
            with ui.row().classes("items-center"):
                inp = ui.number(
                    "USD per million input",
                    value=price.input_per_million if price else None,
                    min=0,
                    format="%.4f",
                )
                out = ui.number(
                    "USD per million output",
                    value=price.output_per_million if price else None,
                    min=0,
                    format="%.4f",
                )

                def save(name=model.model, inp=inp, out=out) -> None:
                    if inp.value is None or out.value is None:
                        ui.notify("enter both prices", type="warning")
                        return
                    cost.save_price(
                        name,
                        ModelPrice(input_per_million=inp.value, output_per_million=out.value),
                        price_path,
                    )
                    manager.refresh()

                ui.button("Save price", on_click=save).props("flat").tooltip(
                    "Keep these prices for this model; the estimates use them from now on"
                )
