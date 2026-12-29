# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The first card under the KPI strip, and the toggle that decides its stack."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from orchestrator.observability.analytics.query.activity_models import (
    BackendDailyTokensRow,
)
from orchestrator.observability.analytics.query.overview_models import (
    TimeSeriesPoint,
)
from orchestrator.observability.dashboard.card_html import card_header_html
from orchestrator.observability.dashboard.charts.usage import usage_over_time
from orchestrator.observability.dashboard.charts.usage_bands import BackendDailyTokens
from orchestrator.observability.dashboard.render_config import PLOTLY_CONFIG

TOKEN_TYPE_MODE = "type"

BACKEND_MODE = "backend"

# Where the picked mode is remembered across a rerun, and the widget the radio
# itself is keyed by. They are distinct: Streamlit owns the widget key and
# resets it with the widget, so the mode is read back off a key of the page's
# own.
STACK_MODE_STATE_KEY = "stack_mode"

STACK_MODE_WIDGET_KEY = "_stack_mode_radio"

STACK_MODE_LABEL = "Stack mode"

CARD_TITLE = "Spend & token usage over time"

CARD_SUBTITLE = "Daily token consumption with cost trend overlaid"


def backend_tokens_by_day(
    backend_daily_rows: Sequence[BackendDailyTokensRow],
) -> BackendDailyTokens:
    """Total a window's known tokens per day and backend, and its runs of unknown total per day, over repeated cells."""
    backend_by_day: dict[date, dict[str, float]] = {}
    unknown_runs: dict[date, int] = {}
    for row in backend_daily_rows:
        by_backend = backend_by_day.setdefault(row.day, {})
        by_backend[row.backend] = (
            by_backend.get(row.backend, 0) + float(row.total_tokens or 0)
        )
        day_unknown = unknown_runs.get(row.day, 0)
        unknown_runs[row.day] = day_unknown + int(row.unknown_token_runs or 0)
    return BackendDailyTokens(backend_by_day, unknown_runs)


def stack_mode_label(mode: str) -> str:
    """Name one stack mode the way the toggle offers it."""
    return "By token type" if mode == TOKEN_TYPE_MODE else "By backend"


def stack_mode_index(mode: str) -> int:
    """Place a remembered mode among the options the radio offers."""
    return 0 if mode == TOKEN_TYPE_MODE else 1


def select_stack_mode(st: Any) -> str:
    """Draw the toggle on the mode the page remembers, and remember it."""
    if STACK_MODE_STATE_KEY not in st.session_state:
        st.session_state[STACK_MODE_STATE_KEY] = TOKEN_TYPE_MODE
    stack_mode = st.radio(
        STACK_MODE_LABEL,
        options=(TOKEN_TYPE_MODE, BACKEND_MODE),
        format_func=stack_mode_label,
        index=stack_mode_index(st.session_state[STACK_MODE_STATE_KEY]),
        horizontal=True,
        label_visibility="collapsed",
        key=STACK_MODE_WIDGET_KEY,
    )
    st.session_state[STACK_MODE_STATE_KEY] = stack_mode
    return stack_mode


def render_hero_usage(
    *,
    st: Any,
    ts_points: Sequence[TimeSeriesPoint],
    backend_daily_rows: Sequence[BackendDailyTokensRow],
) -> None:
    """Render the hero spend and token-usage card."""
    with st.container(border=True):
        st.markdown(
            card_header_html(CARD_TITLE, CARD_SUBTITLE),
            unsafe_allow_html=True,
        )
        stack_mode = select_stack_mode(st)
        backend_by_day = (
            backend_tokens_by_day(backend_daily_rows)
            if stack_mode == BACKEND_MODE
            else None
        )
        st.plotly_chart(
            usage_over_time(
                ts_points,
                backend_rows_by_day=backend_by_day,
                mode=stack_mode,
                title=None,
            ),
            use_container_width=True,
            config=dict(PLOTLY_CONFIG),
        )
