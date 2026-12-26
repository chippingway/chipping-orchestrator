# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How many context compactions a window's runs were observed to make, over the whole filtered selection.

The total reads each run's count and coverage off `extras`, which only the events table holds, so it scans that table
and pins `agent_exit` itself -- uncapped, unlike the run listing beside it -- and reads its one aggregate row back as
the runs in each coverage class, the compactions the measured ones made, and the runs left unknown.
"""
from __future__ import annotations

import unittest
from datetime import datetime
from decimal import Decimal

from orchestrator.observability.analytics.query.breakdown_reads import get_compaction_totals
from orchestrator.observability.analytics.query.compaction_totals import CompactionTotals
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.usage import request_compactions as compactions
from tests.observability.analytics.analytics_assertions import assert_sql_fragments
from tests.observability.analytics.query.query_fake_driver import FakeConnect, FakeConnection
from tests.observability.analytics.query.query_test_support import configured_db_url

_REPO = "owner/r"

_WINDOW_START = datetime.fromisoformat("2026-12-01T00:00:00+00:00")

_WINDOW_END = datetime.fromisoformat("2026-12-14T00:00:00+00:00")

_STAGE_ENTER = "stage_enter"

# Twelve runs: four measured whole with three compactions, two measured in part with at least five -- the driver
# handing a numeric sum back as a `Decimal` -- one unavailable, and five left unknown.
_RUN_COUNTS = (12, 4, 3, 2)
_PARTIAL_COMPACTIONS = 5
_UNAVAILABLE_RUNS = 1
_TOTALS_ROW = (*_RUN_COUNTS, Decimal(_PARTIAL_COMPACTIONS), _UNAVAILABLE_RUNS)
_TOTALS = CompactionTotals(*_RUN_COUNTS, _PARTIAL_COMPACTIONS, _UNAVAILABLE_RUNS)

# A selection holding only runs no count was stated for: each class's sum is NULL.
_UNMEASURED_ROW = (3, 0, None, 0, None, 0)


class CompactionTotalReadTest(unittest.TestCase):
    """The read behind the dashboard's context compaction total."""

    def test_no_database_or_no_agent_exit_is_no_runs(self) -> None:
        with configured_db_url(None):
            totals = get_compaction_totals(connection=FakeConnect().as_read_connection)
        self.assertEqual(totals, CompactionTotals())
        for events in ([_STAGE_ENTER], []):
            with self.subTest(events=events), configured_db_url():
                totals = get_compaction_totals(
                    WindowFilters(events=events),
                    connection=FakeConnect().as_read_connection,
                )
                self.assertEqual(totals, CompactionTotals())

    def test_the_row_reads_back_by_coverage(self) -> None:
        conn = FakeConnection(rows=[_TOTALS_ROW])
        with configured_db_url():
            totals = get_compaction_totals(connection=conn.as_read_connection)
        self.assertEqual(totals, _TOTALS)
        self.assertEqual(
            (totals.measured_runs, totals.observed_compactions, totals.unknown_runs),
            (6, 8, 5),
        )

    def test_unmeasured_runs_sum_to_no_compaction(self) -> None:
        conn = FakeConnection(rows=[_UNMEASURED_ROW])
        with configured_db_url():
            totals = get_compaction_totals(connection=conn.as_read_connection)
        self.assertEqual((totals.observed_compactions, totals.unknown_runs), (0, 3))

    def test_the_scan_counts_every_selected_run(self) -> None:
        # The pinned `agent_exit` condition and the window bind ahead of the coverage classes; the event selection
        # is dropped in favour of the pin, and no cap stands between the total and the runs it covers.
        conn = FakeConnection()
        with configured_db_url():
            get_compaction_totals(
                WindowFilters(start=_WINDOW_START, end=_WINDOW_END, repo=_REPO, events=["agent_exit", _STAGE_ENTER]),
                connection=conn.as_read_connection,
            )
        scan_sql, bindings = conn.executed[0]
        assert_sql_fragments(
            self,
            scan_sql,
            (
                "FROM analytics_events WHERE event = 'agent_exit' AND",
                "extras->>'compaction_coverage'",
                "jsonb_typeof(extras->'compaction_count') = 'number'",
                "THEN (extras->>'compaction_count')::numeric END",
                "FILTER (WHERE coverage = %s AND stated IS NULL)",
            ),
        )
        for absent in ("LIMIT", "analytics_daily_rollup", "analytics_agent_runs", "event IN ("):
            with self.subTest(absent=absent):
                self.assertNotIn(absent, scan_sql)
        classes = (compactions.COMPLETE, compactions.COMPLETE, compactions.PARTIAL, compactions.PARTIAL)
        self.assertEqual(bindings, (_WINDOW_START, _WINDOW_END, _REPO, *classes, compactions.UNAVAILABLE))


if __name__ == "__main__":
    unittest.main()
