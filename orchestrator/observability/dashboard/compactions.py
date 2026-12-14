# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many times the selection's runs had their context compacted: the read, and the fold-out it is worded in.

The recorder states on a run's `agent_exit` how many compaction markers the run's own log carried and how much of that
log the count covers (``usage.request_compactions``), and only while the trajectory sink collects; the sync keeps both
in the row's extras. The page sums them over the whole filtered selection (``query.compaction_totals``), so the total
is not bounded by the run listing's cap. A run measured whole adds its count, a zero included. A run measured in part
adds a lower bound, so one such run makes the total read ``at least``. A run with no marker to count -- an Antigravity
run, whose stream writes none, or a run whose log could not be read -- adds nothing and is named apart. A run whose
record states no count, or one the recorder never writes, is unknown rather than zero; that is every run an earlier
build recorded and every run recorded while the trajectory sink was off.

The read is the key alone, like every panel read beside it: what narrows the total is the window and the selections
every other read shares. Streamlit is the caller's, handed in as a parameter, so this owner imports none.
"""
from __future__ import annotations

from typing import Any

from orchestrator.observability.analytics.query import breakdown_reads
from orchestrator.observability.analytics.query.compaction_totals import CompactionTotals
from orchestrator.observability.dashboard import filter_binding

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


def read_compaction_totals(key: tuple):
    """Read the selection's runs counted by compaction coverage, with the compactions each class observed."""
    return filter_binding.read_filtered(
        breakdown_reads.get_compaction_totals,
        key,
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
