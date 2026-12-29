# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the page draws under the figures, and the whole second wave in order."""
from __future__ import annotations

from orchestrator.observability.dashboard import (
    chart_sections,
    compactions,
    drilldown,
    page_models,
    page_states,
    recent_runs,
    skill_panel,
)
from orchestrator.observability.dashboard.read_plan import PageRead


def render_remaining_widgets(
    modules: page_models.DashboardModules,
    page: page_models.DashboardPage,
    loaded: page_models.LoadedDashboard,
) -> None:
    """Draw the panels beneath the figure cards, and sign the page off."""
    read_results = loaded.read_results
    skill_panel.render_skill_adoption(
        st=modules.st,
        skill_adoption_rows=read_results[PageRead.SKILL_ADOPTION_ROWS],
        skill_rows=read_results[PageRead.SKILL_ROWS],
        skill_matrix_rows=read_results[PageRead.SKILL_MATRIX_ROWS],
    )
    compactions.render_compactions(
        st=modules.st,
        totals=read_results[PageRead.COMPACTION_TOTALS],
    )
    recent_runs.render_recent_runs(
        st=modules.st,
        pd=modules.pd,
        agent_exits=read_results[PageRead.AGENT_EXITS],
        tz_offset_choice=page.controls.timezone_offset,
    )
    drilldown.render_drilldown_view(modules, page.controls.filters)
    page_states.render_dashboard_footer(
        modules,
        page.controls.filters,
        read_results[PageRead.SUMMARY],
    )


def render_dashboard_widgets(
    modules: page_models.DashboardModules,
    page: page_models.DashboardPage,
    loaded: page_models.LoadedDashboard,
) -> None:
    """Draw everything the second wave answered for, in page order."""
    chart_sections.render_chart_widgets(modules, page, loaded)
    render_remaining_widgets(modules, page, loaded)
