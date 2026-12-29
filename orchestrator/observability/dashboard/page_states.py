# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Two states a page leaves through, and the line it ends on."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from orchestrator.observability.analytics.query.cost_cohorts import EMPTY_COST_COHORT
from orchestrator.observability.analytics.query.overview_models import (
    DataExtent,
    Summary,
)
from orchestrator.observability.dashboard import (
    dispatch,
    drilldown,
    page_models,
    summary_html,
)

NO_DATA_MESSAGE = (
    "No analytics events have been recorded yet. Run "
    "`python -m orchestrator.observability.analytics.sync.cli` in the installed environment after some "
    "workflow activity to populate the dashboard."
)
EMPTY_WINDOW_MESSAGE = (
    "No analytics events match the current filters. Broaden the window "
    "or clear a filter to see activity."
)


def render_dashboard_footer(
    modules: page_models.DashboardModules,
    filters: page_models.DashboardFilters,
    summary: Summary,
) -> None:
    """Close the page on the span and the run count it was drawn over."""
    end_date = (filters.window.end - timedelta(days=1)).date()
    window_start = filters.window.start.date().isoformat()
    agent_runs = modules.theme.fmt_num(summary.total_agent_runs)
    modules.st.markdown(
        '<div class="orch-foot">'
        f"Real data · window {window_start} → {end_date.isoformat()} · "
        f"{agent_runs} agent runs</div>",
        unsafe_allow_html=True,
    )


def render_no_data(*, st: Any, extent: DataExtent, theme: Any) -> None:
    """Render the no-data startup state and stop."""
    st.markdown(
        summary_html.topbar_html(
            extent=extent,
            distinct_repos=0,
            total_events=0,
            spend_in_range=EMPTY_COST_COHORT,
            fmt_num=theme.fmt_num,
        ),
        unsafe_allow_html=True,
    )
    st.info(NO_DATA_MESSAGE)
    st.stop()


def render_empty_window(
    modules: page_models.DashboardModules,
    page: page_models.DashboardPage,
) -> None:
    """Log the first wave as the whole load, then draw the empty-window notice and the typed issue's trace, if any."""
    dispatch.log_dashboard_load(
        load_start=page.reads.started_at,
        reads=len(page.reads.first_wave),
        parallel=page.reads.parallel,
    )
    modules.st.info(EMPTY_WINDOW_MESSAGE)
    drilldown.render_drilldown_view(modules, page.controls.filters)
