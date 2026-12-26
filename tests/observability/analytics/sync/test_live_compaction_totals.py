# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many context compactions a filtered selection observed, as a real Postgres sums the records the sync replayed.

The hermetic tests hold the total to the fragments it selects; only a real database can say what its JSONB type
checks, text pattern, and filtered sums answer. The runs replayed here measure a zero, whole counts, and lower bounds,
beside a run no marker could be counted for, values the recorder never writes -- a quoted, negative, fractional or null
count, a count beside an unavailable coverage, a partial coverage with no count, a coverage word it does not write --
a run an earlier build recorded without either field, a stage record, and a measured run in another issue.
"""
from __future__ import annotations

import unittest
from typing import Any

from orchestrator.observability.analytics.query import breakdown_reads
from orchestrator.observability.analytics.query.compaction_totals import CompactionTotals
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.sync import run
from orchestrator.observability.usage import request_compactions as compactions
from tests.observability.analytics import analytics_usage_cases as cases
from tests.observability.analytics.sync import live_evidence_support as live
from tests.observability.analytics.sync.sync_test_support import jsonl_log

_ISSUE = 23

_OTHER_ISSUE = 24

_FRACTION = 1.5


def _stated(issue: int, session: str, **fields: Any) -> dict[str, Any]:
    # Each run names its own session, so no two replay as one content hash.
    return cases.usage_record(issue, cases.REPORTED, cases.DISJOINT, session_id=session, **fields)


def _counted(session: str, count: Any, coverage: Any, issue: int = _ISSUE) -> dict[str, Any]:
    return _stated(
        issue,
        session,
        **{compactions.COMPACTION_COUNT: count, compactions.COMPACTION_COVERAGE: coverage},
    )


def _derived(totals: CompactionTotals) -> tuple[int, int, int]:
    return (totals.measured_runs, totals.observed_compactions, totals.unknown_runs)


_MEASURED = (
    _counted("zero", 0, compactions.COMPLETE),
    _counted("one", 1, compactions.COMPLETE),
    _counted("two", 2, compactions.COMPLETE),
    _counted("cut", 1, compactions.PARTIAL),
    _counted("capped", 2, compactions.PARTIAL),
    _stated(_ISSUE, "agy", **{compactions.COMPACTION_COVERAGE: compactions.UNAVAILABLE}),
)

_UNWRITTEN = (
    _counted("quoted", "2", compactions.COMPLETE),
    _counted("negative", -1, compactions.COMPLETE),
    _counted("fraction", _FRACTION, compactions.COMPLETE),
    _counted("null", None, compactions.COMPLETE),
    _counted("unavailable-counted", 3, compactions.UNAVAILABLE),
    _stated(_ISSUE, "partial-uncounted", **{compactions.COMPACTION_COVERAGE: compactions.PARTIAL}),
    _counted("unknown-word", 1, "whole"),
)

_BESIDE = (
    _stated(_ISSUE, "earlier"),
    cases.stage_record(_ISSUE),
    _counted("elsewhere", 5, compactions.COMPLETE, issue=_OTHER_ISSUE),
)

_RECORDS = (*_MEASURED, *_UNWRITTEN, *_BESIDE)

# The issue's own agent_exit runs: six the recorder could have written, seven values it never writes, one earlier run.
_ISSUE_RUNS = len(_MEASURED) + len(_UNWRITTEN) + 1

_ISSUE_TOTALS = CompactionTotals(
    runs=_ISSUE_RUNS,
    complete_runs=3,
    complete_compactions=3,
    partial_runs=2,
    partial_compactions=3,
    unavailable_runs=1,
)

# Every repository's runs: the other issue's measured run adds one whole run and its five compactions.
_ALL_TOTALS = CompactionTotals(
    runs=_ISSUE_RUNS + 1,
    complete_runs=4,
    complete_compactions=8,
    partial_runs=2,
    partial_compactions=3,
    unavailable_runs=1,
)


class LiveCompactionTotalsTest(unittest.TestCase):
    """Opted into with `ANALYTICS_TEST_DB_URL=<libpq URL>` naming a disposable database."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.database = live.LiveDatabase.from_environment()

    def setUp(self) -> None:
        self.database.reset()

    def test_selection_sums_what_its_runs_measured(self) -> None:
        # A second sync of the same log inserts nothing, so the total reads the
        # same; a value the recorder never writes counts as an unknown run, never
        # as a compaction, and the issue filter leaves the other issue's run out.
        db_url = self.database.db_url
        with jsonl_log(list(_RECORDS)) as path:
            first = run.sync_jsonl_to_postgres(log_path=path, db_url=db_url)
            second = run.sync_jsonl_to_postgres(log_path=path, db_url=db_url)
        self.assertEqual((first.inserted, second.inserted), (len(_RECORDS), 0))
        self.assertEqual(second.skipped_duplicate, len(_RECORDS))
        totals = breakdown_reads.get_compaction_totals(
            WindowFilters(issue=_ISSUE),
            connection=self.database.read_connection,
        )
        self.assertEqual(totals, _ISSUE_TOTALS)
        self.assertEqual(_derived(totals), (5, 6, 8))
        self.assertEqual(breakdown_reads.get_compaction_totals(connection=self.database.read_connection), _ALL_TOTALS)


if __name__ == "__main__":
    unittest.main()
