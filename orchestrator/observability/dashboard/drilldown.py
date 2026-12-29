# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One issue's events, in the order they happened, at the foot of the page.

The subheading is written before the repository is checked, so a number typed too
early still names the issue the notice is about.
"""
from __future__ import annotations

from typing import Any

from orchestrator.observability.analytics.query import connections, raw_reads
from orchestrator.observability.analytics.query.run_models import IssueEventRow
from orchestrator.observability.dashboard import (
    page_models,
    scoped_reads,
    spend_text,
)

MISSING_REPO_MESSAGE = (
    "Pick a specific repo in the sidebar before drilling "
    "into an issue number -- GitHub issue numbers repeat across repos."
)


def drilldown_event_row(event: IssueEventRow) -> dict[str, Any]:
    """The readings one traced event is listed under, in column order."""
    cost = event.cost
    return {
        "ts": event.ts,
        "event": event.event,
        "stage": event.stage,
        "duration (s)": event.duration_s,
        "result": event.result,
        "agent": event.agent_role,
        "backend": event.backend,
        "exit": event.exit_code,
        "cost": None if cost is None else spend_text.spend_line(cost),
    }


def read_issue_trace(
    filters: page_models.DashboardFilters,
) -> list[IssueEventRow]:
    """Read one issue's trace through the scope the page's reads are issued in."""
    return scoped_reads.scoped_read(raw_reads.get_issue_events, filters.selection)


def render_drilldown_view(
    modules: page_models.DashboardModules,
    filters: page_models.DashboardFilters,
) -> None:
    """Render the typed issue's trace once a repository is picked too, and nothing where no issue is typed.

    With no repository, or no event recorded, a notice stands in its place, and a failed read draws its own banner.
    """
    if filters.issue_input is None:
        return
    modules.st.subheader(f"Issue #{filters.issue_input} drill-down")
    repo = filters.selection.repo
    if repo is None:
        modules.st.info(MISSING_REPO_MESSAGE)
        return
    try:
        trace = read_issue_trace(filters)
    except connections.AnalyticsReadError as error:
        modules.st.error(f"Issue drill-down failed: {error}")
        return
    if trace:
        modules.st.dataframe(
            modules.pd.DataFrame(
                [drilldown_event_row(event) for event in trace],
            ),
            use_container_width=True,
        )
    else:
        modules.st.info(
            "No analytics events recorded for "
            f"`{repo}#{filters.issue_input}` under the current filters."
        )
