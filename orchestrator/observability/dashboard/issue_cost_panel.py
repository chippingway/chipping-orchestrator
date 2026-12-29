# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Who a window's spend went to: the costliest issues, and the backends run.

The two columns render different empty states, because they are empty for
different reasons. An issue is ranked whether or not its runs state an amount, so
the ranking is empty only where no issue matched at all; the cards beside it are
drawn from `agent_exit` rows alone, so their absence is the window having no
run to report.

The columns are split 7:5 because a ranked table of repositories and issue numbers needs
the room a stack of single-backend cards does not.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from orchestrator.observability.analytics.query.cost_models import (
    BackendEfficiencyRow,
)
from orchestrator.observability.analytics.query.run_models import (
    IssueSummaryRow,
)
from orchestrator.observability.dashboard.backend_card import (
    backend_efficiency_card_html,
)
from orchestrator.observability.dashboard.card_html import card_header_html
from orchestrator.observability.dashboard.issue_table import issues_table_html
from orchestrator.observability.dashboard.kpis import top_expensive_issues

NO_AGENT_EXITS_MESSAGE = "No `agent_exit` rows match the current filters."

NO_ISSUES_MESSAGE = "No issues match the current filters."


def render_issues_and_backends(
    *,
    st: Any,
    theme: Any,
    issues_rows: Sequence[IssueSummaryRow],
    backend_rows: Sequence[BackendEfficiencyRow],
) -> None:
    """Render the top-cost issues and backend-efficiency columns."""
    issues_column, backend_column = st.columns([7, 5])
    with issues_column, st.container(border=True):
        st.markdown(
            card_header_html(
                "Most expensive issues",
                "Ranked by stated cost, a subtotal at its known part",
            ),
            unsafe_allow_html=True,
        )
        expensive = top_expensive_issues(issues_rows)
        if expensive:
            st.markdown(issues_table_html(expensive), unsafe_allow_html=True)
        else:
            st.info(NO_ISSUES_MESSAGE)
    with backend_column, st.container(border=True):
        st.markdown(
            card_header_html(
                "Backend efficiency",
                "Cost density, cache leverage, $/run",
            ),
            unsafe_allow_html=True,
        )
        if backend_rows:
            for row in backend_rows:
                st.markdown(
                    backend_efficiency_card_html(row, theme=theme),
                    unsafe_allow_html=True,
                )
        else:
            st.info(NO_AGENT_EXITS_MESSAGE)
