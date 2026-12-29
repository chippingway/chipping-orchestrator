# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Where a window's spend landed across the lifecycle, as two paired bars.

The columns are split 7:5 because a stage name needs the room a round bucket
does not.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from orchestrator.observability.analytics.query.cost_cohorts import CostCohort
from orchestrator.observability.analytics.query.cost_models import (
    ReviewRoundBucketRow,
)
from orchestrator.observability.analytics.query.run_models import StageBreakdown
from orchestrator.observability.dashboard import render_config
from orchestrator.observability.dashboard.breakdown_text import breakdown_note
from orchestrator.observability.dashboard.card_html import card_header_html, card_note_html
from orchestrator.observability.dashboard.charts.cost_review import (
    cost_by_review_round,
    review_panel_height,
)
from orchestrator.observability.dashboard.charts.cost_stage import cost_by_stage, stage_panel_height


def render_split_note(st: Any, cohorts: Sequence[CostCohort]) -> None:
    """Close a split's card on what its bars add up to; a split with no bar notes nothing."""
    if cohorts:
        st.markdown(
            card_note_html(breakdown_note(cohorts)),
            unsafe_allow_html=True,
        )


def paired_bars_height(
    stage_rows: Sequence[StageBreakdown],
    review_rows: Sequence[ReviewRoundBucketRow],
) -> int:
    """The height both bar panels are pinned to: whichever needs more for its rows beneath its legend."""
    return max(stage_panel_height(stage_rows), review_panel_height(review_rows))


def render_stage_review_bars(
    *,
    st: Any,
    stage_rows: Sequence[StageBreakdown],
    review_round_rows: Sequence[ReviewRoundBucketRow],
) -> None:
    """Render aligned per-stage and per-review-round cost bars."""
    bars_height = paired_bars_height(stage_rows, review_round_rows)
    stage_column, round_column = st.columns([7, 5])
    with stage_column, st.container(border=True):
        st.markdown(
            card_header_html(
                "Cost by workflow stage",
                "Where spend lands across the issue lifecycle",
            ),
            unsafe_allow_html=True,
        )
        st.plotly_chart(
            cost_by_stage(stage_rows, height=bars_height),
            use_container_width=True,
            config=dict(render_config.PLOTLY_CONFIG),
        )
        render_split_note(st, [row.cost for row in stage_rows])
    with round_column, st.container(border=True):
        st.markdown(
            card_header_html(
                "Development and review by round",
                "Developer and reviewer spend per review cycle",
            ),
            unsafe_allow_html=True,
        )
        st.plotly_chart(
            cost_by_review_round(
                review_round_rows,
                height=bars_height,
            ),
            use_container_width=True,
            config=dict(render_config.PLOTLY_CONFIG),
        )
        render_split_note(st, [row.cost for row in review_round_rows])
