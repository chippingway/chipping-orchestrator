# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""When the window's agents actually ran, as a weekday-by-hour grid."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from orchestrator.observability.analytics.query.activity_models import (
    HourlyHeatmapPoint,
)
from orchestrator.observability.dashboard import render_config
from orchestrator.observability.dashboard.card_html import card_header_html
from orchestrator.observability.dashboard.charts.heatmap import (
    hour_weekday_heatmap,
)
from orchestrator.observability.dashboard.filters import (
    TZ_OFFSET_OPTIONS,
    format_tz_offset,
)

CARD_TITLE = "When agents run"

TZ_SELECT_LABEL = "Timezone"

# The key the picked offset is remembered under. The page reads it back at the
# top of the next rerun to issue the heatmap read, so the widget and that read
# have to name the same one.
TZ_OFFSET_STATE_KEY = "tz_offset_hours"

TZ_SELECT_HELP = (
    'Shifts heatmap bucketing and the "Recent agent runs" '
    "`ts` column to the selected UTC offset. `ts` is stored in UTC."
)


def card_subtitle(timezone_label: str) -> str:
    """Name the zone the grid's hour columns are already bucketed in."""
    return f"Token volume by hour ({timezone_label}) × weekday"


def render_activity_heatmap(
    *,
    st: Any,
    heatmap_rows: Sequence[HourlyHeatmapPoint],
    tz_offset_choice: int,
) -> None:
    """Render the weekday-by-hour token-volume heatmap."""
    timezone_label = format_tz_offset(int(tz_offset_choice))
    with st.container(border=True):
        st.markdown(
            card_header_html(CARD_TITLE, card_subtitle(timezone_label)),
            unsafe_allow_html=True,
        )
        st.selectbox(
            TZ_SELECT_LABEL,
            TZ_OFFSET_OPTIONS,
            key=TZ_OFFSET_STATE_KEY,
            format_func=format_tz_offset,
            help=TZ_SELECT_HELP,
        )
        st.plotly_chart(
            hour_weekday_heatmap(heatmap_rows, tz_label=timezone_label),
            use_container_width=True,
            config=dict(render_config.PLOTLY_CONFIG),
        )
