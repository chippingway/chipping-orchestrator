# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a usage figure draws over its stack rather than in it: the subtotal marker, the cost line, and its gaps.

Each of the two markers is drawn, and legended, only in a window with a day it marks.
What each stands for is under "Chart builders" behind
`docs/observability.md#dashboard-orchestratorappsanalytics_dashboardpy`.
"""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from orchestrator.observability.dashboard import spend_text
from orchestrator.observability.dashboard.charts.usage_bands import (
    BackendDailyTokens,
    plotted_spend,
)
from orchestrator.observability.dashboard.charts.usage_series import (
    UsageChartData,
    date_axis,
    usage_stack_totals,
)
from orchestrator.observability.dashboard.palette import INK, MUTED_TEXT
from orchestrator.observability.usage import cost_evidence as usage_cost

if TYPE_CHECKING:
    from plotly import graph_objects as go

_COLOR_KEY = "color"

# The completeness a day's spend is drawn with a filled marker at: all of its
# usage priced, or none to price. Any other day is drawn open.
_FILLED_COMPLETENESS = (usage_cost.COMPLETE, usage_cost.NO_USAGE)

_FILLED_MARKER = "circle"

_OPEN_MARKER = "circle-open"

# What a day the series never reached reads as on the hover of the mark at its gap.
UNREAD_COST = "No cost reading for this day"


def add_unknown_totals_trace(
    figure: go.Figure,
    usage: UsageChartData,
    backend_rows_by_day: BackendDailyTokens | None,
    mode: str,
) -> None:
    """Mark each day whose stack leaves out a run of unknown token total, on top of that stack."""
    from plotly import graph_objects as go

    unknown = [int(usage.unknown_runs.get(day, 0)) for day in usage.days]
    if not any(unknown):
        return
    heights = usage_stack_totals(
        usage.days,
        usage.daily,
        backend_rows_by_day=backend_rows_by_day,
        mode=mode,
    )
    marked = zip(heights, unknown, strict=True)
    figure.add_trace(
        go.Scatter(
            x=date_axis(usage.days),
            y=[height if runs else None for height, runs in marked],
            customdata=[spend_text.token_note(runs) for runs in unknown],
            name="Token total unknown",
            mode="markers",
            marker={"symbol": "triangle-down-open", "size": 9, _COLOR_KEY: MUTED_TEXT},
            hovertemplate="%{x}<br>Tokens: %{customdata}<extra></extra>",
        )
    )


def add_usage_cost_trace(
    figure: go.Figure,
    usage: UsageChartData,
) -> None:
    """Overlay the day's spend on the secondary axis, worded and marked by its completeness."""
    from plotly import graph_objects as go

    readings = [_cost_reading(usage, day) for day in usage.days]
    figure.add_trace(
        go.Scatter(
            x=date_axis(usage.days),
            y=[reading[0] for reading in readings],
            customdata=[reading[1] for reading in readings],
            name="Cost",
            mode="lines+markers",
            line={_COLOR_KEY: INK, "width": 2},
            marker={"size": 5, _COLOR_KEY: INK, "symbol": [reading[2] for reading in readings]},
            yaxis="y2",
            hovertemplate="%{x}<br>Cost: %{customdata}<extra></extra>",
        )
    )


def add_unstated_cost_trace(
    figure: go.Figure,
    usage: UsageChartData,
) -> None:
    """Mark each day the cost line leaves a gap at on the cost axis' baseline, so its hover still says why."""
    from plotly import graph_objects as go

    readings = [_cost_reading(usage, day) for day in usage.days]
    unstated = [reading[0] is None for reading in readings]
    if not any(unstated):
        return
    figure.add_trace(
        go.Scatter(
            x=date_axis(usage.days),
            y=[float(0) if missing else None for missing in unstated],
            customdata=[reading[1] for reading in readings],
            name="Cost not stated",
            mode="markers",
            marker={
                "symbol": "x-thin-open",
                "size": 10,
                _COLOR_KEY: MUTED_TEXT,
                "line": {"width": 2, _COLOR_KEY: MUTED_TEXT},
            },
            yaxis="y2",
            cliponaxis=False,
            hovertemplate="%{x}<br>Cost: %{customdata}<extra></extra>",
        )
    )


def _cost_reading(usage: UsageChartData, day: date) -> tuple[float | None, str, str]:
    """Where one day's cost point sits, what its hover says, and the marker it is drawn with."""
    cohort = usage.costs.get(day)
    if cohort is None:
        return None, UNREAD_COST, _OPEN_MARKER
    filled = cohort.evidence.completeness in _FILLED_COMPLETENESS
    return plotted_spend(cohort), spend_text.spend_line(cohort), _FILLED_MARKER if filled else _OPEN_MARKER
