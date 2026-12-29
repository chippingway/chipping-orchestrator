# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The `WHERE` clause one filter set becomes, per table it is scanned against.

One builder answers for all three targets, so the raw events table, the
agent-run view, and the daily rollup cannot disagree about what a filter means:
the base table binds the window against `ts`, the rollup against its `day`
key with the bounds projected to dates, and the view drops the `events`
selection its columns cannot carry. What changes between them is the time
column and which selections survive -- never how a multiselect is read (`filters`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from orchestrator.observability.analytics.query.filters import (
    WhereBuilder,
    WindowFilters,
)


def day_bound(bound: datetime | None) -> Any:
    if isinstance(bound, datetime):
        return bound.date()
    return bound


def build_where(
    filters: WindowFilters,
    *,
    time_column: str,
    day_bounds: bool,
) -> tuple[str, list[Any]]:
    """Build a base-table or daily-rollup predicate from common filters."""
    builder = WhereBuilder()
    start = day_bound(filters.start) if day_bounds else filters.start
    end = day_bound(filters.end) if day_bounds else filters.end
    builder.add_scalar(time_column, start, operator=">=")
    builder.add_scalar(time_column, end, operator="<")
    builder.add_scalar("repo", filters.repo)
    builder.add_scalar(
        "issue",
        None if filters.issue is None else int(filters.issue),
    )
    builder.add_selection("event", filters.events)
    builder.add_selection("stage", filters.stages)
    return builder.render()


def build_window_where(
    filters: WindowFilters,
) -> tuple[str, list[Any]]:
    """Compose the shared `WHERE` clause for window-scoped queries.

    Returns (clause, params); the clause includes a leading `WHERE`
    when at least one filter is set, or an empty string otherwise.

    ``issue`` narrows to a single GitHub issue number, whether or not ``repo`` is set.
    """
    return build_where(filters, time_column="ts", day_bounds=False)


def build_view_window_where(
    filters: WindowFilters,
) -> tuple[str, list[Any]]:
    """`build_window_where` minus the ``events`` clause.

    Use against `analytics_agent_runs` queries. Callers must have
    already short-circuited on `agent_event_excluded(events)` so
    the event-filter contract is honored before the SQL is built.
    """
    return build_window_where(filters.without_events())


DAILY_ROLLUP_VIEW = "analytics_daily_rollup"


def build_rollup_window_where(
    filters: WindowFilters,
) -> tuple[str, list[Any]]:
    """`build_window_where` translated to the rollup's `day` column.

    Sub-day-aligned bounds collapse to day granularity: the rollup carries no finer resolution.
    """
    return build_where(filters, time_column="day", day_bounds=True)
