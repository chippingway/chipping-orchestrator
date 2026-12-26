# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The six reads whose grouping key the day-bucketed rollup threw away.

Each one takes the `WindowFilters` it narrows by and the `ReadConnection` it
runs on, and hands the filtered window to the projection owner beside it
through the shared skeleton in `requests`, which answers an unconfigured
database and an excluded selection with the read's empty answer.

The column the rollup does not carry is what these six have in common. A
review round, a cost source, and one run's own token split are per-run facts
the day bucket aggregated away, so those three scan the agent-run view; an hour
of day is what that bucket rounded off, so the heatmap stays on the events
table beneath it; and why a run went unpriced, like how many context
compactions it was observed to make, rides in its `extras` blob, which only the
events table holds, so those two counts scan it too.

The agent-run view has no `event` column to push a selection into, so the
three reads on it return nothing without dialing when the selection excludes
`agent_exit`: the filter baked into the view could never match. The heatmap
scans the events table, where that selection becomes an ordinary predicate, so
no short circuit applies to it. The unpriced-reason count and the compaction
total pin `agent_exit` on that table themselves, as the view does, so they
short-circuit alike.
"""

from __future__ import annotations

from orchestrator.observability.analytics.query.activity_models import (
    BackendDailyTokensRow,
    HourlyHeatmapPoint,
)
from orchestrator.observability.analytics.query.backend_tokens import (
    backend_daily_token_rows,
)
from orchestrator.observability.analytics.query.compaction_totals import (
    CompactionTotals,
    selection_compaction_totals,
)
from orchestrator.observability.analytics.query.conditions import agent_event_excluded
from orchestrator.observability.analytics.query.cost_coverage import cost_coverage_rows
from orchestrator.observability.analytics.query.cost_models import (
    CostCoverageRow,
    ReviewRoundBucketRow,
    UnpricedReasonRow,
)
from orchestrator.observability.analytics.query.filters import UNFILTERED, WindowFilters
from orchestrator.observability.analytics.query.hourly_heatmaps import (
    hourly_heatmap_rows,
)
from orchestrator.observability.analytics.query.requests import CONFIGURED, ReadConnection, answer_read
from orchestrator.observability.analytics.query.review_rounds import review_round_rows
from orchestrator.observability.analytics.query.unpriced_reasons import unpriced_reason_rows


def get_review_round_breakdown(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[ReviewRoundBucketRow]:
    """Return per-review-round development and review cost buckets."""
    return answer_read(
        connection,
        [],
        lambda query: review_round_rows(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_cost_coverage(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[CostCoverageRow]:
    """Return token-volume coverage grouped by cost source."""
    return answer_read(
        connection,
        [],
        lambda query: cost_coverage_rows(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_unpriced_reasons(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[UnpricedReasonRow]:
    """Return the window's unpriced runs counted per model and reason, uncapped."""
    return answer_read(
        connection,
        [],
        lambda query: unpriced_reason_rows(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_compaction_totals(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> CompactionTotals:
    """Return the window's runs counted by compaction coverage, with the compactions observed, uncapped."""
    return answer_read(
        connection,
        CompactionTotals(),
        lambda query: selection_compaction_totals(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_backend_daily_tokens(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[BackendDailyTokensRow]:
    """Return daily token totals grouped by backend."""
    return answer_read(
        connection,
        [],
        lambda query: backend_daily_token_rows(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_hourly_heatmap(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
    tz_offset_hours: int = 0,
) -> list[HourlyHeatmapPoint]:
    """Return weekday-by-hour activity cells in the requested timezone."""
    return answer_read(connection, [], lambda query: hourly_heatmap_rows(query, filters, tz_offset_hours))
