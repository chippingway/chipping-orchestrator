# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The top of the page, and the load the choices made there open.

What each selection narrows is the filter contract in the dashboard section behind
`docs/observability.md#dashboard-orchestratorappsanalytics_dashboardpy`.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.dashboard import (
    date_filter,
    filters,
    page_models,
    read_mode,
    read_plan,
    windows,
)

SIDEBAR_HEADER = "Filters"

# The repository box's first option, and the one value it answers with that
# names no repository. It is offered even where the database holds none, so the
# box reads as a filter set to everything rather than as a broken control.
ALL_REPOS = "All"

EVENT_FILTER_HELP = (
    "Narrows every widget. An empty selection means "
    "'show nothing for these events'."
)

STAGE_FILTER_HELP = (
    "Narrows every widget. An empty selection means "
    "'show nothing for these stages'."
)

ISSUE_FILTER_HELP = (
    "Enter `123` or `#123` to narrow every widget to one "
    "issue AND render the per-issue event trace at the "
    "bottom. Requires a specific repo above."
)


@dataclass(frozen=True)
class SidebarSelections:
    repo: str
    events: Sequence[str]
    stages: Sequence[str]
    issue_input: str


def render_sidebar_filters(*, st: Any, options: Any) -> SidebarSelections:
    """Render sidebar filters and return their unresolved selections."""
    with st.sidebar:
        st.header(SIDEBAR_HEADER)
        repo_options = (ALL_REPOS,)
        if options.repos:
            repo_options = (ALL_REPOS, *options.repos)
        repo_choice = st.selectbox("Repo", repo_options, index=0)
        event_choice = st.multiselect(
            "Events",
            list(options.events),
            default=list(options.events),
            help=EVENT_FILTER_HELP,
        )
        stage_choice = st.multiselect(
            "Stages",
            list(options.stages),
            default=list(options.stages),
            help=STAGE_FILTER_HELP,
        )
        issue_input = st.text_input(
            "Issue number",
            value="",
            help=ISSUE_FILTER_HELP,
        )
    return SidebarSelections(
        repo=repo_choice,
        events=event_choice,
        stages=stage_choice,
        issue_input=issue_input,
    )


def timezone_choice(st: Any) -> int:
    """Report the offset a run is displayed in, seeding it where the session holds none."""
    # The selectbox inside the activity card writes this key; where the
    # session holds none, the default seeded here is the zone the page reads
    # its hours in.
    if "tz_offset_hours" not in st.session_state:
        st.session_state.tz_offset_hours = filters.DEFAULT_TZ_OFFSET_HOURS
    return int(st.session_state.tz_offset_hours)


def resolve_dashboard_filters(
    window: windows.DateWindow,
    selections: SidebarSelections,
    options: Any,
) -> page_models.DashboardFilters:
    """Normalize one sidebar pass into the filters the read waves and the issue trace are narrowed by.

    The typed issue number narrows the selection only once a repository is
    picked; it is kept beside the selection either way.
    """
    repo = None
    if selections.repo != ALL_REPOS:
        repo = selections.repo
    issue_input = filters.parse_issue_number(selections.issue_input)
    return page_models.DashboardFilters(
        selection=WindowFilters(
            start=window.start,
            end=window.end,
            repo=repo,
            events=selections.events,
            stages=filters.resolve_stage_filter(selections.stages, options.stages),
            issue=None if repo is None else issue_input,
        ),
        issue_input=issue_input,
    )


def render_dashboard_controls(
    modules: page_models.DashboardModules,
    extent: Any,
    options: Any,
) -> page_models.DashboardControls:
    """Draw the sidebar and the filter bar, and read both back as controls."""
    selections = render_sidebar_filters(st=modules.st, options=options)
    timezone_offset = timezone_choice(modules.st)
    topbar_slot = modules.st.empty()
    window_meta = date_filter.render_date_filter_bar(
        st=modules.st,
        extent=extent,
        extent_min_d=extent.min_ts.date(),
        extent_max_d=extent.max_ts.date(),
    )
    return page_models.DashboardControls(
        filters=resolve_dashboard_filters(window_meta[0], selections, options),
        topbar_slot=topbar_slot,
        meta_slot=window_meta[1],
        timezone_offset=timezone_offset,
    )


def prepare_dashboard_page(
    modules: page_models.DashboardModules,
    extent: Any,
    options: Any,
) -> page_models.DashboardPage:
    """Draw those controls, then stage the load they narrow, its clock started before either wave is issued."""
    controls = render_dashboard_controls(modules, extent, options)
    readers = read_plan.widget_readers(
        st=modules.st,
        keys=read_plan.build_read_keys(controls.filters.selection),
        tz_offset_choice=controls.timezone_offset,
    )
    return page_models.DashboardPage(
        extent=extent,
        controls=controls,
        reads=read_plan.DashboardReadPlan(
            first_wave=readers[0],
            second_wave=readers[1],
            parallel=read_mode.dashboard_parallel_reads_enabled(),
            started_at=perf_counter(),
        ),
    )
