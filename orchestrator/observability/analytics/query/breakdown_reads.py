# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The six breakdowns read off the agent-run view or the events table rather than the daily rollup.

Which table each scans is
`docs/observability.md#read-model-orchestratorobservabilityanalyticsquery`. The heatmap
scans the events table, where an event selection becomes an ordinary predicate, so
no short circuit applies to it. The other five count `agent_exit` rows alone,
so a selection excluding them (`conditions.agent_event_excluded`) is answered without dialing.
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
