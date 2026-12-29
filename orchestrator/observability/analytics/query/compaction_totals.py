# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many context compactions a window's runs were observed to make, over the whole filtered selection.

A run is read only in the shape the current producer writes (`usage.request_compactions`): a `complete` or `partial`
coverage beside a count that is a JSON number spelling a whole count of zero or more, or an `unavailable` coverage
beside no count at all. Every other run is unknown: counted among the selection's runs and in no class.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.analytics.query.conditions import AGENT_EXIT_CONDITION, prepend_where_condition
from orchestrator.observability.analytics.query.execution import ReadQuery
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.predicates import build_window_where
from orchestrator.observability.usage import request_compactions as compactions

# A run's count where it is a JSON number spelling a whole count, NULL otherwise. Only a CASE fixes the order Postgres
# evaluates the test and the cast in, so a malformed value is never cast.
_COUNT = f"extras->'{compactions.COMPACTION_COUNT}'"
_COUNT_TEXT = f"(extras->>'{compactions.COMPACTION_COUNT}')"
_COUNTED = (
    f"CASE WHEN jsonb_typeof({_COUNT}) = 'number' AND {_COUNT_TEXT} ~ '^[0-9]+$' "
    f"THEN {_COUNT_TEXT}::numeric END"
)

# The coverage classes, each counted over the runs in it and, for the two that state a count, summed.
_TOTALS = (
    "COUNT(*) AS runs, "
    "COUNT(*) FILTER (WHERE coverage = %s AND counted IS NOT NULL) AS complete_runs, "
    "SUM(counted) FILTER (WHERE coverage = %s) AS complete_compactions, "
    "COUNT(*) FILTER (WHERE coverage = %s AND counted IS NOT NULL) AS partial_runs, "
    "SUM(counted) FILTER (WHERE coverage = %s) AS partial_compactions, "
    "COUNT(*) FILTER (WHERE coverage = %s AND stated IS NULL) AS unavailable_runs"
)
_CLASS_BINDINGS = (
    compactions.COMPLETE,
    compactions.COMPLETE,
    compactions.PARTIAL,
    compactions.PARTIAL,
    compactions.UNAVAILABLE,
)


@dataclass(frozen=True)
class CompactionTotals:
    """How many context compactions a selection's runs were observed to make, by the coverage each run states.

    Every `agent_exit` run the selection holds is counted in `runs` and in at
    most one coverage class. `complete_compactions` is the exact total of the
    `complete_runs`, a measured zero included; `partial_compactions` is a lower
    bound for the `partial_runs`; the `unavailable_runs` established no count;
    and the `unknown_runs`
    left over state no coverage, or a coverage and count the current
    producer never writes together. Zero-valued by default, so the
    read's empty answer (`requests.answer_read`) is a selection of no runs.

    What makes a run's coverage complete, partial, or unavailable is in the "Compaction counts" paragraph behind
    `docs/observability.md#usage-parser-orchestratorobservabilityusage`.
    """

    runs: int = 0
    complete_runs: int = 0
    complete_compactions: int = 0
    partial_runs: int = 0
    partial_compactions: int = 0
    unavailable_runs: int = 0

    @property
    def measured_runs(self) -> int:
        """The runs a count was established for, exact or a lower bound."""
        return self.complete_runs + self.partial_runs

    @property
    def observed_compactions(self) -> int:
        """Every compaction the measured runs were observed to make: a lower bound wherever some run is partial."""
        return self.complete_compactions + self.partial_compactions

    @property
    def unknown_runs(self) -> int:
        """The runs no coverage class holds."""
        return self.runs - self.measured_runs - self.unavailable_runs


def compaction_totals_from_row(row: Sequence[Any]) -> CompactionTotals:
    """Project the one aggregate row onto its result model; a class holding no run sums to zero."""
    return CompactionTotals(
        runs=int(row[0] or 0),
        complete_runs=int(row[1] or 0),
        complete_compactions=int(row[2] or 0),
        partial_runs=int(row[3] or 0),
        partial_compactions=int(row[4] or 0),
        unavailable_runs=int(row[5] or 0),
    )


def selection_compaction_totals(query: ReadQuery, filters: WindowFilters) -> CompactionTotals:
    """Return the selection's runs counted by compaction coverage, with the compactions each class observed."""
    where, bindings = build_window_where(filters.without_events())
    where = prepend_where_condition(where, AGENT_EXIT_CONDITION)
    rows = query.select(
        f"WITH runs AS (SELECT extras->>'{compactions.COMPACTION_COVERAGE}' AS coverage, "
        f"{_COUNTED} AS counted, {_COUNT} AS stated FROM analytics_events{where}) "
        f"SELECT {_TOTALS} FROM runs",
        [*bindings, *_CLASS_BINDINGS],
    )
    if not rows:
        return CompactionTotals()
    return compaction_totals_from_row(rows[0])
