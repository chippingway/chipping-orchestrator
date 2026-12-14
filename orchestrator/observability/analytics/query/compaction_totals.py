# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many context compactions a window's runs were observed to make, over the whole filtered selection.

A run's count and its coverage are the `compaction_count` and `compaction_coverage` its `agent_exit` record carried
into the `extras` blob, which neither the agent-run view nor the rollup holds, so this read scans the events table and
pins `event = 'agent_exit'` itself, as the unpriced-reason count does -- uncapped, so the total covers every run the
filters select rather than the newest few the run listing shows.

A run is read only in the shape the current producer writes (`usage.request_compactions`): a `complete` or `partial`
coverage beside a count that is a JSON number spelling a whole count of zero or more, or an `unavailable` coverage
beside no count at all. Every other run -- one an earlier build recorded, one recorded with the trajectory sink off,
and one whose fields are malformed -- is unknown: counted among the selection's runs and in no class, and nothing
infers a count for it.

The result is carried the way a cost is, never as one number (`CompactionTotals`): the runs are counted by the
coverage each states, so a measured zero, a lower bound over runs measured in part, and runs whose count is
unavailable or unknown stay four answers. It is defined beside its one read rather than among the result families,
since no other read answers with it.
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
    bound for the `partial_runs`, whose collection covered only part of their
    invocation; the `unavailable_runs` established no count, their source
    marking no compaction or nothing of the run read; and the `unknown_runs`
    left over were recorded with no count -- their requests not collected, as
    with the trajectory sink off, or recorded by an earlier build -- or with
    one in no shape the current producer writes. Zero-valued by default, so a
    database that is not configured, and a selection excluding `agent_exit`,
    read as a selection of no runs.
    """

    runs: int = 0
    complete_runs: int = 0
    complete_compactions: int = 0
    partial_runs: int = 0
    partial_compactions: int = 0
    unavailable_runs: int = 0

    @property
    def measured_runs(self) -> int:
        """The runs a count was established for, whole or in part."""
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
