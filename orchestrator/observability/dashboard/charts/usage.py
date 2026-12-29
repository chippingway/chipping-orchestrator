# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The hero figure a window's spend and token usage is read off.

One figure carries both: the day's tokens as a stack of bands and the day's
spend as a line over them. They are drawn together because the question the
page is opened with is whether a day's cost tracks the work behind it, and two
panels side by side would make that a comparison across two axes rather than a
reading of one.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from orchestrator.observability.analytics.query.overview_models import (
    TimeSeriesPoint,
)
from orchestrator.observability.dashboard.charts.primitives import empty_figure
from orchestrator.observability.dashboard.charts.usage_axis import (
    USAGE_CHART_HEIGHT,
    usage_layout,
)
from orchestrator.observability.dashboard.charts.usage_bands import (
    BackendDailyTokens,
)
from orchestrator.observability.dashboard.charts.usage_overlays import (
    add_unknown_totals_trace,
    add_unstated_cost_trace,
    add_usage_cost_trace,
)
from orchestrator.observability.dashboard.charts.usage_traces import (
    add_usage_stack_traces,
    prepare_usage_data,
)

if TYPE_CHECKING:
    from plotly import graph_objects as go


def usage_over_time(
    points: Sequence[TimeSeriesPoint],
    *,
    backend_rows_by_day: BackendDailyTokens | None = None,
    mode: str = "type",
    title: str | None = "Spend & token usage over time",
) -> go.Figure:
    """Build stacked daily token usage with a cost-line overlay."""
    from plotly import graph_objects as go

    usage = prepare_usage_data(points, backend_rows_by_day, mode)
    if usage is None:
        return empty_figure(
            "No events match the current filters.",
            height=USAGE_CHART_HEIGHT,
        )
    figure = go.Figure()
    add_usage_stack_traces(figure, usage, backend_rows_by_day, mode)
    add_unknown_totals_trace(figure, usage, backend_rows_by_day, mode)
    add_unstated_cost_trace(figure, usage)
    add_usage_cost_trace(figure, usage)
    figure.update_layout(
        **usage_layout(usage, backend_rows_by_day, mode, title)
    )
    return figure
