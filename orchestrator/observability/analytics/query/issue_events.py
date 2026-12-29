# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One issue's event trace, oldest first.

Ordering ties break on `id`, which is the
insertion order, so two events recorded in the same instant still read back in
the order the sync stored them.

What a row carries beyond the columns the page tabulates, and why, is
`docs/observability.md#read-model-orchestratorobservabilityanalyticsquery`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from orchestrator.observability.analytics.query.conditions import prepend_where_condition
from orchestrator.observability.analytics.query.cost_cohorts import EVENT_RUN_COST_SQL, cost_cohort
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.predicates import build_window_where
from orchestrator.observability.analytics.query.query_rows import IssueEventQueryRow, issue_event_row
from orchestrator.observability.analytics.query.raw_values import (
    bool_or_none,
    float_or_none,
    int_or_none,
    json_object,
)
from orchestrator.observability.analytics.query.run_models import IssueEventRow
from orchestrator.observability.usage.cost_evidence import CostEvidence

_SELECTED_COLUMNS = ", ".join((*IssueEventQueryRow._fields[:-1], EVENT_RUN_COST_SQL))


def issue_event_from_row(row: Sequence[Any]) -> IssueEventRow:
    """Project one traced-event row onto its result model."""
    query_row = issue_event_row(row)
    return IssueEventRow(
        ts=query_row.ts,
        event=query_row.event,
        stage=query_row.stage,
        duration_s=float_or_none(query_row.duration_s),
        event_result=query_row.result,
        agent_role=query_row.agent_role,
        backend=query_row.backend,
        exit_code=int_or_none(query_row.exit_code),
        cost=_run_cost(query_row.cost),
        agent_spec=query_row.agent_spec,
        session_id=query_row.session_id,
        resume_session_id=query_row.resume_session_id,
        review_round=int_or_none(query_row.review_round),
        retry_count=int_or_none(query_row.retry_count),
        timed_out=bool_or_none(query_row.timed_out),
        extras=json_object(query_row.extras),
    )


def _run_cost(cells: Sequence[Any]) -> CostEvidence | None:
    """A run's stored cost; none for an event that is not a run."""
    run = cost_cohort(cells)
    return None if run.is_empty else run.evidence


def issue_event_rows(
    query: ReadQuery,
    filters: WindowFilters,
    repo: str,
    issue: int,
) -> list[IssueEventRow]:
    """Return every selected event for one issue, oldest first."""
    where, bindings = build_window_where(filters)
    where = prepend_where_condition(where, "repo = %s AND issue = %s")
    rows = query.select(
        f"SELECT {_SELECTED_COLUMNS} "
        f"FROM analytics_events{where} "
        "ORDER BY ts ASC, id ASC",
        [repo, int(issue), *bindings],
    )
    return [issue_event_from_row(row) for row in rows]
