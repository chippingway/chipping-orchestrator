# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many times the selection's runs had their context compacted: the fold-out the total is worded in.

What a run's count covers is in the `agent_exit` records section behind
`docs/observability.md#analytics-sink-analytics_log_path`.
"""
from __future__ import annotations

from typing import Any

from orchestrator.observability.analytics.query.compaction_totals import CompactionTotals

COMPACTIONS_LABEL = "Context compactions"

NOT_MEASURED = "not measured"

AT_LEAST = "at least"

MEASURED_WHOLE = "measured whole"

MEASURED_IN_PART = "measured in part"

NO_MARKERS = "with no compaction marker to count"

NO_COUNT = "recorded without a count"

COMPACTIONS_NOTE = (
    "A compaction is one explicit marker in a run's own log: a Codex `compacted` record or a Claude"
    " `compact_boundary` frame, counted once, never from lines a resumed session carried over or from a repeated"
    " notice. A run measured in part hit a collection limit -- a log line too long to read, too many markers or"
    " requests to track, or a marker it could not tell from a repeat -- or had log lines it could not read, so its"
    " count is a lower bound."
    " Antigravity writes no compaction marker, and a run whose log could not be read has none to count. A run"
    " recorded without a count -- while the trajectory sink was off, or by an earlier version -- is unknown, never"
    " zero."
)


def compactions_label(totals: CompactionTotals) -> str:
    """The fold-out's label: the observed total, a lower bound once a run was measured in part, or `not measured`."""
    if not totals.measured_runs:
        return f"{COMPACTIONS_LABEL}: {NOT_MEASURED}"
    observed = f"{totals.observed_compactions:,}"
    if totals.partial_runs:
        observed = f"{AT_LEAST} {observed}"
    return f"{COMPACTIONS_LABEL}: {observed}"


def coverage_lines(totals: CompactionTotals) -> list[str]:
    """The selection's runs by coverage, with what each class observed; a class holding no run is left out."""
    whole = _counted(totals.complete_compactions, "compaction")
    in_part = _counted(totals.partial_compactions, "compaction")
    stated = (
        (totals.complete_runs, f"{MEASURED_WHOLE} · {whole}"),
        (totals.partial_runs, f"{MEASURED_IN_PART} · {AT_LEAST} {in_part}"),
        (totals.unavailable_runs, NO_MARKERS),
        (totals.unknown_runs, NO_COUNT),
    )
    return [_run_line(runs, coverage) for runs, coverage in stated if runs]


def render_compactions(*, st: Any, totals: CompactionTotals) -> None:
    """Draw the selection's compaction total in a collapsed fold-out; nothing where it holds no run."""
    if not totals.runs:
        return
    bullets = [f"- {line}" for line in coverage_lines(totals)]
    with st.expander(compactions_label(totals), expanded=False):
        st.markdown("\n".join(bullets))
        st.caption(COMPACTIONS_NOTE)


def _counted(number: int, noun: str) -> str:
    plural = "" if number == 1 else "s"
    return f"{number:,} {noun}{plural}"


def _run_line(runs: int, coverage: str) -> str:
    return f"{_counted(runs, 'run')} {coverage}"
