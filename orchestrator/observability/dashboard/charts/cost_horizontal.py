# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The generic cost ranking, largest bar on top.

Rows of `(label, subtitle, cost, color)` become one bar each, a row optionally
carrying the figure drawn past its bar and the line its hover adds, for a
caller that words its own amounts. They are ordered by spend unless the caller
has already ranked them, a row whose cost is `None` -- one stating no amount --
below every row that states one, a zero included. The whole series is then
flipped on the way out, because a Plotly bar axis draws the first row at the
bottom, and every column together, or a label would part company with the
amount beside it. A row that names no color falls back to the caller's accent
and then to the page's, so a ranking is one hue rather than a striped chart,
and a row that words no figure is labelled by its amount on the shared money
label.

Plotly lives in the optional `dashboard` dependency group, so the figure is
built with an import inside the call: importing this owner has to work in the
default install, which does not carry it.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

from orchestrator.observability.dashboard.charts.cost_layout import (
    HorizontalCostLayout,
    apply_horizontal_cost_layout,
)
from orchestrator.observability.dashboard.charts.primitives import (
    empty_figure,
    monospace_textfont,
    two_line_y_ticks,
)
from orchestrator.observability.dashboard.formatting import fmt_money
from orchestrator.observability.dashboard.palette import ACCENT

if TYPE_CHECKING:
    from plotly import graph_objects as go

# The height an empty ranking is drawn at, which is what a single-row panel
# comes to: an empty card the size of one bar rather than of the window it
# would have filled.
DEFAULT_CHART_HEIGHT = 120


class RankedCost(NamedTuple):
    """One row of a ranking; a plain `(label, subtitle, cost, color)` tuple reads as one with nothing worded."""

    label: str
    sub: str
    cost: float | None
    color: str | None = None
    figure: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class HorizontalBars:
    """The columns of a ranking, each already in render order."""

    labels: Sequence[str]
    subs: Sequence[str]
    costs: Sequence[float]
    colors: Sequence[str]
    figures: Sequence[str]
    notes: Sequence[str]


def horizontal_bars_data(
    rows: Sequence[tuple],
    accent: str | None,
    preserve_order: bool,
) -> HorizontalBars:
    """Rank the rows, unless the caller ordered them, and flip them."""
    ranked = [RankedCost(*row) for row in rows]
    if not preserve_order:
        ranked.sort(key=cost_item_sort_key)
    ordered = list(reversed(ranked))
    costs = [float(row.cost or 0) for row in ordered]
    return HorizontalBars(
        labels=[row.label for row in ordered],
        subs=[row.sub for row in ordered],
        costs=costs,
        colors=[row.color or accent or ACCENT for row in ordered],
        figures=[
            fmt_money(cost) if row.figure is None else row.figure
            for row, cost in zip(ordered, costs, strict=True)
        ],
        notes=[row.note or "" for row in ordered],
    )


def cost_item_sort_key(row: tuple) -> tuple[bool, float]:
    """Rank a row by spend descending, one stating no amount below every one that states any."""
    cost = RankedCost(*row).cost
    return cost is None, -(cost or 0)


def cost_horizontal_bars(
    rows: Sequence[tuple],
    *,
    title: str | None = None,
    accent: str | None = None,
    preserve_order: bool = False,
    height: int | None = None,
) -> go.Figure:
    """Render generic horizontal cost bars, or the empty placeholder for no rows."""
    from plotly import graph_objects as go

    if not rows:
        return empty_figure(
            "No data matches the current filters.",
            height=height or DEFAULT_CHART_HEIGHT,
        )
    bars = horizontal_bars_data(rows, accent, preserve_order)
    worded = any(bars.notes)
    figure = go.Figure(
        go.Bar(
            x=bars.costs,
            y=two_line_y_ticks(bars.labels, bars.subs),
            orientation="h",
            marker_color=bars.colors,
            text=list(bars.figures),
            textposition="outside",
            textfont=monospace_textfont(),
            cliponaxis=False,
            customdata=list(bars.notes) if worded else None,
            hovertemplate="%{y}: %{customdata}<extra></extra>" if worded else "%{y}: $%{x:,.2f}<extra></extra>",
        )
    )
    apply_horizontal_cost_layout(
        figure,
        HorizontalCostLayout(
            title=title,
            row_count=len(bars.costs),
            height=height,
        ),
    )
    return figure
