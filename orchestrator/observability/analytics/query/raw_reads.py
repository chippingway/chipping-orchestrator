# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The five reads answered off the raw events table, row by row.

Each filtered one takes the `WindowFilters` it narrows by and the
`ReadConnection` it runs on, and hands the filtered window to the projection
owner beside it through the shared skeleton in `requests`, which answers an
unconfigured database and an excluded selection with the read's empty model.
The two that describe the whole database -- the values its filters offer and
how far its data reaches -- take a connection alone.

A cap of zero on the two capped listings, and a cleared multiselect on the
issue trace, are answered before any connection is dialed: no row can match,
so the read returns nothing. Two inputs are rejected
instead. An unknown `sort_by` raises, because silently falling back to the
default ordering would hand a caller a differently-ranked table than the one it
asked for; and an issue trace without a repository or an issue number raises,
because GitHub issue numbers repeat across repositories and a trace without
both would read runs that share nothing but a number.
"""

from __future__ import annotations

from dataclasses import replace

from orchestrator.observability.analytics.query.agent_exits import recent_agent_exit_rows
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filter_options import (
    filter_options_from_rows,
    filter_options_sql,
)
from orchestrator.observability.analytics.query.filters import UNFILTERED, WindowFilters
from orchestrator.observability.analytics.query.issue_events import issue_event_rows
from orchestrator.observability.analytics.query.issue_summaries import (
    ISSUE_SORT_BY_OPTIONS,
    SORT_BY_LAST_SEEN,
    issue_summary_rows,
)
from orchestrator.observability.analytics.query.overview_models import (
    DataExtent,
    FilterOptions,
)
from orchestrator.observability.analytics.query.raw_values import empty_filter_selected
from orchestrator.observability.analytics.query.requests import CONFIGURED, ReadConnection, answer_read
from orchestrator.observability.analytics.query.run_models import (
    AgentExitRow,
    IssueEventRow,
    IssueSummaryRow,
)

RECENT_EXIT_LIMIT = 50

ISSUE_LIMIT = 100


def get_filter_options(*, connection: ReadConnection = CONFIGURED) -> FilterOptions:
    """Return distinct values populating the dashboard filters."""
    return answer_read(
        connection,
        FilterOptions(),
        lambda query: filter_options_from_rows(query.select(filter_options_sql())),
    )


def get_data_extent(*, connection: ReadConnection = CONFIGURED) -> DataExtent:
    """Return the minimum and maximum recorded event timestamps."""
    return answer_read(connection, DataExtent(), _data_extent)


def get_recent_agent_exits(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
    limit: int = RECENT_EXIT_LIMIT,
) -> list[AgentExitRow]:
    """Return the newest filtered agent-exit rows, nothing for a cap of zero or less."""
    return answer_read(
        connection,
        [],
        lambda query: recent_agent_exit_rows(query, filters, limit),
        excluded=limit <= 0,
    )


def get_issues(
    filters: WindowFilters = UNFILTERED,
    *,
    connection: ReadConnection = CONFIGURED,
    limit: int = ISSUE_LIMIT,
    sort_by: str = SORT_BY_LAST_SEEN,
) -> list[IssueSummaryRow]:
    """Return one aggregate row for each issue in the selected window.

    Raises `ValueError` for a `sort_by` outside `ISSUE_SORT_BY_OPTIONS`, and
    returns nothing for a cap of zero or less.
    """
    if sort_by not in ISSUE_SORT_BY_OPTIONS:
        raise ValueError(
            f"unknown sort_by {sort_by!r}; expected one of {sorted(ISSUE_SORT_BY_OPTIONS)}",
        )
    return answer_read(
        connection,
        [],
        lambda query: issue_summary_rows(query, filters, limit, sort_by),
        excluded=limit <= 0,
    )


def get_issue_events(
    filters: WindowFilters,
    *,
    connection: ReadConnection = CONFIGURED,
) -> list[IssueEventRow]:
    """Return every selected event for one issue, oldest first.

    Raises `ValueError` unless `filters` names both a repository and an issue
    number.
    """
    repo, issue = filters.repo, filters.issue
    if repo is None or issue is None:
        raise ValueError("an issue trace needs both a repository and an issue number")
    return answer_read(
        connection,
        [],
        lambda query: issue_event_rows(query, replace(filters, repo=None, issue=None), repo, issue),
        excluded=empty_filter_selected(filters.events) or empty_filter_selected(filters.stages),
    )


def _data_extent(query: ReadQuery) -> DataExtent:
    rows = query.select(
        "SELECT MIN(ts) AS data_min_ts, MAX(ts) AS data_max_ts FROM analytics_events",
    )
    if not rows:
        return DataExtent()
    min_ts, max_ts = rows[0]
    return DataExtent(min_ts=min_ts, max_ts=max_ts)
