# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How the page words the context compactions its selection observed, and which read that total comes from.

The total is drawn from one uncapped read of the whole filtered selection, so the page's read of it is issued against
a database stood in for on the connection owner: the page's own cache key goes in, the filters it carries reach the
query as its bindings, and the one row the stand-in answers comes back as the totals. What an operator sees is then
read off the recording page: the fold-out's label, the runs listed under each coverage, and the note explaining them.
A measured zero reads as a count, a run measured in part turns the total into a lower bound, and a selection holding
only runs with no marker to count, or runs recorded without a count, reads as not measured rather than as zero.
"""

from __future__ import annotations

import unittest
from contextlib import nullcontext
from functools import partial
from typing import Any
from unittest.mock import patch

from orchestrator.observability.analytics.query import connection_cache, filters as query_filters
from orchestrator.observability.analytics.query.compaction_totals import CompactionTotals
from orchestrator.observability.dashboard import compactions, read_plan, windows
from tests.observability.analytics.query.query_fake_driver import FakeConnection
from tests.observability.dashboard.dashboard_test_support import MAY01, MAY07, utc_midnight
from tests.observability.dashboard.section_render_test_support import RecordingPage

_WINDOW = windows.DateWindow(start=utc_midnight(MAY01), end=utc_midnight(MAY07))

_REPO = "owner/repo"

_STAGE = "implementing"

_ISSUE = 42

# What one run narrowed by every filter stores its reads under, and the same selection leaving `agent_exit` out.
_KEY = query_filters.WindowFilters(
    start=_WINDOW.start,
    end=_WINDOW.end,
    repo=_REPO,
    events=("agent_exit", "stage_enter"),
    stages=(_STAGE,),
    issue=_ISSUE,
)

_NO_RUNS_KEY = query_filters.WindowFilters(
    start=_WINDOW.start,
    end=_WINDOW.end,
    repo=_REPO,
    events=("stage_enter",),
    stages=(_STAGE,),
    issue=_ISSUE,
)

# The filters the key carries, in the order the query binds them, then the coverage each class is read under.
_BOUND = (
    _WINDOW.start,
    _WINDOW.end,
    _REPO,
    _ISSUE,
    _STAGE,
    "complete",
    "complete",
    "partial",
    "partial",
    "unavailable",
)

_LABEL = compactions.COMPACTIONS_LABEL

_WHOLE_RUNS = 2

_PART_RUNS = 3

_OBSERVED = 4

_PART_OBSERVED = 1200

_ALL_RUNS = 11

_MEASURED_ZERO = CompactionTotals(runs=_WHOLE_RUNS, complete_runs=_WHOLE_RUNS)

_IN_PART = CompactionTotals(
    runs=_ALL_RUNS,
    complete_runs=_WHOLE_RUNS,
    complete_compactions=_OBSERVED,
    partial_runs=_PART_RUNS,
    partial_compactions=_PART_OBSERVED,
    unavailable_runs=1,
)

# The one row the database answers that selection with, its columns in the order the query selects them.
_IN_PART_ROW = (_ALL_RUNS, _WHOLE_RUNS, _OBSERVED, _PART_RUNS, _PART_OBSERVED, 1)

_NO_MARKERS = CompactionTotals(runs=1, unavailable_runs=1)

_UNKNOWN = CompactionTotals(runs=_PART_RUNS)

# Each selection, the label its fold-out names itself by, and the runs listed under it by coverage.
_WORDED = (
    (_MEASURED_ZERO, f"{_LABEL}: 0", ["2 runs measured whole · 0 compactions"]),
    (
        _IN_PART,
        f"{_LABEL}: at least 1,204",
        [
            "2 runs measured whole · 4 compactions",
            "3 runs measured in part · at least 1,200 compactions",
            "1 run with no compaction marker to count",
            "5 runs recorded without a count",
        ],
    ),
    (_NO_MARKERS, f"{_LABEL}: not measured", ["1 run with no compaction marker to count"]),
    (_UNKNOWN, f"{_LABEL}: not measured", ["3 runs recorded without a count"]),
)


def _read(key: Any, database: FakeConnection) -> Any:
    """Issue the page's compaction read under `key`, on a connection scope yielding `database`."""
    with patch.object(connection_cache, "analytics_connection", partial(nullcontext, database)):
        return read_plan.issue_page_read(read_plan.PageRead.COMPACTION_TOTALS, key)


def _drawn(totals: CompactionTotals) -> list[Any]:
    page = RecordingPage()
    compactions.render_compactions(st=page, totals=totals)
    return page.markup


class CompactionWordingTest(unittest.TestCase):
    """What the fold-out says for each mix of coverage a selection can hold."""

    def test_each_selection_reads_its_coverage(self) -> None:
        # The label is what a collapsed fold-out shows, so it carries the total
        # itself; the body says how many runs each coverage holds, leaving out
        # a coverage no run holds, and the note explains all four once.
        for totals, label, listed in _WORDED:
            with self.subTest(label=label, totals=totals):
                bullets = "\n".join(f"- {line}" for line in listed)
                self.assertEqual(
                    _drawn(totals),
                    [(label, {"expanded": False}), (bullets, {}), (compactions.COMPACTIONS_NOTE, {})],
                )

    def test_a_selection_with_no_run_draws_nothing(self) -> None:
        # An unconfigured database, a window holding no `agent_exit` row, and
        # an event filter leaving them out all answer the empty total.
        self.assertEqual(_drawn(CompactionTotals()), [])


class CompactionReadTest(unittest.TestCase):
    """The read the total is drawn from, issued under the page's key against a stood-in database."""

    def test_the_key_is_read_as_its_filters(self) -> None:
        # Every filter the key was hashed from narrows the query, and the one
        # row the database answers is the selection's totals.
        database = FakeConnection(rows=[_IN_PART_ROW])
        totals = _read(_KEY, database)
        self.assertEqual(totals, _IN_PART)
        self.assertEqual([bound for _, bound in database.executed], [_BOUND])

    def test_a_filter_leaving_runs_out_is_not_read(self) -> None:
        # A key whose events leave `agent_exit` out selects no run, so the
        # database is never asked and the total holds no run.
        database = FakeConnection(rows=[_IN_PART_ROW])
        self.assertEqual(_read(_NO_RUNS_KEY, database), CompactionTotals())
        self.assertEqual(database.executed, [])


if __name__ == "__main__":
    unittest.main()
