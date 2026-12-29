# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How one page load's two waves are driven, and what a failed one says.

What each wave holds, and the load line an operator reads, are in the dashboard
section behind `docs/observability.md#dashboard-orchestratorappsanalytics_dashboardpy`.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from time import perf_counter
from typing import Any

from orchestrator.observability.analytics.query import connections
from orchestrator.observability.dashboard import fanout, read_plan

LOADING_INDICATOR_MESSAGE = "Loading analytics…"
ReadResults = dict[str, Any]
log = logging.getLogger("orchestrator._dashboard_read_dispatch")


def dispatch_reads(readers, *, st: Any, parallel: bool):
    """Run one wave, answering an `AnalyticsReadError` with a single banner and the stop that ends the script."""
    try:
        return fanout.fan_out_reads(readers, parallel=parallel)
    except connections.AnalyticsReadError as error:
        st.error(
            f"Analytics query failed: {error}. The dashboard cannot render "
            "without database access; check Postgres connectivity and reload."
        )
        st.stop()


def log_dashboard_load(
    *,
    load_start: float,
    reads: int,
    parallel: bool,
) -> None:
    """Emit the one line a completed load is measured by."""
    log.info(
        "dashboard.load: total=%.1fs reads=%d parallel=%s",
        perf_counter() - load_start,
        reads,
        "true" if parallel else "false",
    )


def run_read_waves(
    reads: read_plan.DashboardReadPlan,
    *,
    st: Any,
    render_first_wave: Callable[[ReadResults], Any],
) -> tuple[ReadResults, Any] | None:
    """Dispatch both read waves, merge their data, and log the full load.

    A first render answering `None` skips the second wave and that log line.
    """
    with st.spinner(LOADING_INDICATOR_MESSAGE):
        read_results = dispatch_reads(
            reads.first_wave,
            st=st,
            parallel=reads.parallel,
        )
        first_wave = render_first_wave(read_results)
        if first_wave is None:
            return None
        read_results.update(
            dispatch_reads(
                reads.second_wave,
                st=st,
                parallel=reads.parallel,
            )
        )
    log_dashboard_load(
        load_start=reads.started_at,
        reads=reads.total_reads,
        parallel=reads.parallel,
    )
    return read_results, first_wave
