# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where a window's money went, beside whether the runs behind it held up.

The columns are split 7:5, with the repository ranking
in the wider column, since a bar labelled by a repository needs the gutter that
six short tiles and a day strip do not.
"""
from __future__ import annotations

from datetime import timedelta

from orchestrator.observability.dashboard import page_models, render_config
from orchestrator.observability.dashboard.breakdown_text import breakdown_note
from orchestrator.observability.dashboard.card_html import (
    card_header_html,
    card_note_html,
    reliability_tiles_html,
)
from orchestrator.observability.dashboard.charts.cost_repo import cost_by_repo
from orchestrator.observability.dashboard.charts.throughput import (
    done_per_day_bars,
)
from orchestrator.observability.dashboard.kpis import reliability_tile_data


def render_repo_and_reliability(
    modules: page_models.DashboardModules,
    panel: page_models.ReliabilityPanelData,
) -> None:
    """Render repository spend and reliability throughput."""
    repo_column, reliability_column = modules.st.columns([7, 5])
    with repo_column, modules.st.container(border=True):
        modules.st.markdown(
            card_header_html(
                "Cost by repository",
                "Spend across managed repos",
            ),
            unsafe_allow_html=True,
        )
        modules.st.plotly_chart(
            cost_by_repo(panel.repos),
            use_container_width=True,
            config=dict(render_config.PLOTLY_CONFIG),
        )
        if panel.repos:
            modules.st.markdown(
                card_note_html(breakdown_note(repo.cost for repo in panel.repos)),
                unsafe_allow_html=True,
            )
    with reliability_column, modules.st.container(border=True):
        modules.st.markdown(
            card_header_html(
                "Reliability & throughput",
                "Run health and issues resolved per day",
            ),
            unsafe_allow_html=True,
        )
        raw_tiles = reliability_tile_data(
            panel.summary,
            resolved=panel.resolved,
            rejected=panel.rejected,
        )
        modules.st.markdown(
            reliability_tiles_html(
                raw_tiles,
                fmt_num=modules.theme.fmt_num,
            ),
            unsafe_allow_html=True,
        )
        modules.st.plotly_chart(
            done_per_day_bars(
                panel.throughput,
                window_start=panel.window.start.date(),
                window_end=(panel.window.end - timedelta(days=1)).date(),
                title=None,
            ),
            use_container_width=True,
            config=dict(render_config.PLOTLY_CONFIG),
        )
