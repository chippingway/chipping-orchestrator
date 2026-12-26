# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The seven reads answered off the day-bucketed rollup rather than the events.

Each one takes the `WindowFilters` it narrows by and the `ReadConnection` it
runs on, and hands the filtered window to the projection owner beside it
through the shared skeleton in `requests`, which answers an unconfigured
database and an excluded selection with the read's empty model.

A window bounded by whole days is what these seven have in common, and what
lets them scan the rollup instead of the events table: a page framing a window
asks for totals, a comparison against the window before it, a daily series, and
the stage, backend, repository, and throughput breakdowns across it -- none of
which needs a row's own timestamp.

A backend comparison is about finished runs, so an event selection that
excludes `agent_exit` returns nothing without dialing: the pinned filter under
it could never match.
"""

from __future__ import annotations

from orchestrator.observability.analytics.query import (
    backend_efficiency as _backend_efficiency,
    kpi_totals as _kpi_totals,
    repo_breakdowns as _repo_breakdowns,
    stage_breakdowns as _stage_breakdowns,
    summary_queries as _summary_queries,
    throughput_days as _throughput_days,
    time_series as _time_series,
)
from orchestrator.observability.analytics.query.activity_models import ThroughputDayRow
from orchestrator.observability.analytics.query.conditions import agent_event_excluded
from orchestrator.observability.analytics.query.cost_models import BackendEfficiencyRow, RepoBreakdownRow
from orchestrator.observability.analytics.query.filters import UNFILTERED, WindowFilters
from orchestrator.observability.analytics.query.overview_models import Summary, TimeSeriesPoint
from orchestrator.observability.analytics.query.requests import CONFIGURED, ReadConnection, answer_read
from orchestrator.observability.analytics.query.run_models import StageBreakdown
from orchestrator.observability.analytics.query.summary_results import summary_from_rows


def get_summary(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> Summary:
    """Return aggregate counts for the selected reporting window."""
    return answer_read(
        connection,
        Summary(),
        lambda query: summary_from_rows(_summary_queries.query_summary_rows(query, filters)),
    )


def get_kpi_prev(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> Summary:
    """Return previous-window scalar totals used by KPI comparisons."""
    return answer_read(connection, Summary(), lambda query: _kpi_totals.kpi_prev_summary(query, filters))


def get_time_series(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[TimeSeriesPoint]:
    """Return daily event, cost, and token aggregates."""
    return answer_read(connection, [], lambda query: _time_series.time_series_rows(query, filters))


def get_stage_breakdown(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[StageBreakdown]:
    """Return per-stage activity and cost aggregates."""
    return answer_read(connection, [], lambda query: _stage_breakdowns.stage_breakdown_rows(query, filters))


def get_backend_efficiency(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[BackendEfficiencyRow]:
    """Return per-backend agent-run efficiency aggregates."""
    return answer_read(
        connection,
        [],
        lambda query: _backend_efficiency.backend_efficiency_rows(query, filters),
        excluded=agent_event_excluded(filters.events),
    )


def get_repo_breakdown(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[RepoBreakdownRow]:
    """Return per-repository activity aggregates."""
    return answer_read(connection, [], lambda query: _repo_breakdowns.repo_breakdown_rows(query, filters))


def get_throughput_breakdown(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[ThroughputDayRow]:
    """Return daily resolved and rejected issue counts."""
    return answer_read(connection, [], lambda query: _throughput_days.throughput_rows(query, filters))
