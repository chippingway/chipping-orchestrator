# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The runs themselves, listed under the panels that summarize them."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta
from typing import Any

from orchestrator.observability.analytics.query.run_models import AgentExitRow
from orchestrator.observability.dashboard import filters, spend_text, unpriced_text

NO_AGENT_EXITS_MESSAGE = "No `agent_exit` rows match the current filters."
RECENT_RUNS_LABEL = "Recent agent runs"


def recent_run_row(
    exit_row: AgentExitRow,
    offset: timedelta,
) -> dict[str, Any]:
    """The readings one run is listed under, in the order they are columns."""
    return {
        "ts": filters.shift_ts(exit_row.ts, offset),
        "repo": exit_row.repo,
        "issue": exit_row.issue,
        "stage": exit_row.stage,
        "agent": exit_row.agent_role,
        "backend": exit_row.backend,
        "duration (s)": exit_row.duration_s,
        "exit": exit_row.exit_code,
        "timed out": exit_row.timed_out,
        "round": exit_row.review_round,
        "retry": exit_row.retry_count,
        "input tokens": exit_row.input_tokens,
        "output tokens": exit_row.output_tokens,
        "total tokens": exit_row.total_tokens,
        "cost": spend_text.spend_line(exit_row.cost),
        "unpriced reason": unpriced_text.run_reasons_text(exit_row.cost, exit_row.unpriced_reasons),
    }


def render_recent_runs(
    *,
    st: Any,
    pd: Any,
    agent_exits: Sequence[AgentExitRow],
    tz_offset_choice: int,
) -> None:
    """Render recent agent runs in the selected timezone."""
    with st.expander(RECENT_RUNS_LABEL, expanded=False):
        if not agent_exits:
            st.info(NO_AGENT_EXITS_MESSAGE)
            return
        offset = timedelta(hours=int(tz_offset_choice))
        st.dataframe(
            pd.DataFrame(
                [recent_run_row(exit_row, offset) for exit_row in agent_exits],
            ),
            use_container_width=True,
        )
