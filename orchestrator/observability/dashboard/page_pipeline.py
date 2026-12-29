# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the page draws between its two read waves, and the load it stages."""
from __future__ import annotations

from datetime import timedelta
from functools import partial
from typing import Any

from orchestrator.observability.analytics.query.overview_models import Summary
from orchestrator.observability.dashboard import (
    card_html,
    cost_details,
    dispatch,
    insights,
    kpi_strip,
    page_models,
    page_states,
    summary_html,
)
from orchestrator.observability.dashboard.read_plan import PageRead


def render_topbar_and_meta(
    modules: page_models.DashboardModules,
    page: page_models.DashboardPage,
    summary: Summary,
) -> None:
    """Fill the two slots the controls left above the panels."""
    page.controls.topbar_slot.markdown(
        summary_html.topbar_html(
            extent=page.extent,
            distinct_repos=summary.distinct_repos,
            total_events=summary.total_events,
            spend_in_range=summary.cost,
            fmt_num=modules.theme.fmt_num,
        ),
        unsafe_allow_html=True,
    )
    filters = page.controls.filters
    page.controls.meta_slot.markdown(
        summary_html.filter_meta_html(
            from_d=filters.window.start.date(),
            to_d=(filters.window.end - timedelta(days=1)).date(),
            days=filters.days,
            runs=summary.total_agent_runs,
            fmt_num=modules.theme.fmt_num,
        ),
        unsafe_allow_html=True,
    )


def render_dashboard_insights(
    modules: page_models.DashboardModules,
    summary: Summary,
) -> None:
    """Raise the banners a window is worth interrupting the page for."""
    banners = insights.compute_insights(summary)
    if banners:
        modules.st.markdown(
            card_html.insights_html(banners),
            unsafe_allow_html=True,
        )


def render_first_wave(
    modules: page_models.DashboardModules,
    page: page_models.DashboardPage,
    read_results: dict[str, Any],
) -> page_models.DashboardKpis | None:
    """Draw the chrome, then the strip; a window with no event gets its notice instead, and `None`, ending the load."""
    summary = read_results[PageRead.SUMMARY]
    render_topbar_and_meta(modules, page, summary)
    cost_details.render_cost_details(
        modules,
        summary.cost,
        read_results[PageRead.COST_COVERAGE_ROWS],
        read_results[PageRead.UNPRICED_REASON_ROWS],
    )
    if summary.total_events == 0:
        page_states.render_empty_window(modules, page)
        return None
    render_dashboard_insights(modules, summary)
    kpi_values = kpi_strip.build_kpi_strip_data(
        kpi_strip.KpiInputs(
            theme=modules.theme,
            summary=summary,
            prev_summary=read_results[PageRead.PREV_SUMMARY],
            ts_points=read_results[PageRead.TS_POINTS],
            throughput_rows=read_results[PageRead.THROUGHPUT_ROWS],
            review_round_rows=read_results[PageRead.REVIEW_ROUND_ROWS],
            days_in_window=page.controls.filters.days,
        )
    )
    modules.st.markdown(
        summary_html.kpi_strip_html(kpi_values[0]),
        unsafe_allow_html=True,
    )
    return page_models.DashboardKpis(*kpi_values)


def load_dashboard_data(
    modules: page_models.DashboardModules,
    page: page_models.DashboardPage,
) -> page_models.LoadedDashboard | None:
    """Run the staged load, drawing the chrome between its two waves; None where the first ended it."""
    loaded = dispatch.run_read_waves(
        page.reads,
        st=modules.st,
        render_first_wave=partial(render_first_wave, modules, page),
    )
    if loaded is None:
        return None
    read_results, kpis = loaded
    return page_models.LoadedDashboard(read_results=read_results, kpis=kpis)
