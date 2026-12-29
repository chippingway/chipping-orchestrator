# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The newest agent runs in a window, newest first and capped.

A run's cost is read off the evidence the sync filed on its row
(`EVENT_RUN_COST_SQL`), never re-derived from its tokens or its `cost_source`
tag. How a row recorded without evidence, reasons, or an invocation reads is
`docs/observability.md#read-model-orchestratorobservabilityanalyticsquery`.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from orchestrator.observability.analytics.invocation_identity import recorded_invocation
from orchestrator.observability.analytics.query import conditions as _conditions, predicates as _predicates
from orchestrator.observability.analytics.query.cost_cohorts import EVENT_RUN_COST_SQL, cost_cohort
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.query_rows import agent_exit_row
from orchestrator.observability.analytics.query.raw_values import (
    bool_or_none,
    decoded_json,
    empty_filter_selected,
    float_or_none,
    int_or_none,
)
from orchestrator.observability.analytics.query.run_models import AgentExitRow
from orchestrator.observability.usage.unpriced import stated_reasons

# The identity as the text Postgres renders its stored JSONB value as, so the
# one decode the row gets keeps an object and a string apart: an adapted JSONB
# string would hand back text a second decode turns into the object it spells.
STORED_INVOCATION_SQL = "(extras->'invocation')::text"


def agent_exit_from_row(row: Sequence[Any]) -> AgentExitRow:
    """Project one recent-agent-exit row onto its result model."""
    query_row = agent_exit_row(row)
    return AgentExitRow(
        ts=query_row.ts,
        repo=query_row.repo,
        issue=int(query_row.issue),
        stage=query_row.stage,
        agent_role=query_row.agent_role,
        backend=query_row.backend,
        duration_s=float_or_none(query_row.duration_s),
        exit_code=int_or_none(query_row.exit_code),
        timed_out=bool_or_none(query_row.timed_out),
        review_round=int_or_none(query_row.review_round),
        retry_count=int_or_none(query_row.retry_count),
        input_tokens=int_or_none(query_row.input_tokens),
        output_tokens=int_or_none(query_row.output_tokens),
        total_tokens=int_or_none(query_row.total_tokens),
        cost=cost_cohort(query_row.cost).evidence,
        unpriced_reasons=stated_reasons(decoded_json(query_row.unpriced_reasons)),
        invocation=recorded_invocation(decoded_json(query_row.invocation)),
    )


def recent_agent_exit_rows(
    query: ReadQuery,
    filters: WindowFilters,
    limit: int,
) -> list[AgentExitRow]:
    """Return the newest filtered agent-exit rows, up to `limit`."""
    if _conditions.agent_event_excluded(filters.events):
        return []
    if empty_filter_selected(filters.stages):
        return []
    where, bindings = _predicates.build_window_where(filters.without_events())
    where = _conditions.prepend_where_condition(where, "event = %s")
    bindings.insert(0, "agent_exit")
    bindings.append(int(limit))
    rows = query.select(
        "SELECT ts, repo, issue, stage, agent_role, backend, "
        "duration_s, exit_code, timed_out, review_round, retry_count, "
        "input_tokens, output_tokens, total_tokens, extras->'unpriced_reasons', "
        f"{STORED_INVOCATION_SQL}, "
        f"{EVENT_RUN_COST_SQL} "
        f"FROM analytics_events{where} "
        "ORDER BY ts DESC LIMIT %s",
        bindings,
    )
    return [agent_exit_from_row(row) for row in rows]
