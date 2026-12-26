# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the review usefulness read answers over the producers' lines replayed into a real Postgres.

The hermetic test answers both scans from the rows the sync inserted; only a
real database runs them: the event filter, the oldest-first order, the JSONB
identity join of each observation's `source` to a run's `invocation` -- a run
stored without one joining none -- and the cost cells, token total, and exit
status read off the run's own row. The scenario's lines are replayed twice, the
second replay inserting nothing. A window ending before round one's last run
exits selects only the records written before it, and still joins that run.
"""
from __future__ import annotations

import json
from datetime import datetime

from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.usefulness_reads import get_review_usefulness
from orchestrator.observability.analytics.sync import run
from tests.observability.analytics.observations.observation_test_support import SinkCase
from tests.observability.analytics.query import usefulness_scenario as scenario, usefulness_test_support as expected
from tests.observability.analytics.query.usefulness_producers import CENTS, REPO, ProducedLog
from tests.observability.analytics.sync import live_evidence_support as live
from tests.observability.analytics.sync.sync_test_support import raw_jsonl_log

# The processes of round one, and the one whose run closes it: the second developer answering it.
_ROUND_ONE = (1, 2, 3, 4)

_ROUND_ONE_CLOSED = _ROUND_ONE[-1]


def _exited_at(lines: list[str], ordinal: int) -> datetime:
    """When the run charged `ordinal` exited, read off its line as written."""
    exited = next(
        line for line in lines
        if '"event": "agent_exit"' in line and f'"ordinal": {ordinal},' in line
    )
    return datetime.fromisoformat(json.loads(exited)["ts"])


class LiveUsefulnessReadsTest(SinkCase, expected.ScenarioAssertions):
    """The scenario replayed twice into a disposable Postgres, then read back."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.database = live.LiveDatabase.from_environment()

    def setUp(self) -> None:
        super().setUp()
        self.database.reset()
        self.lines = scenario.produced_lines(ProducedLog(self.path))
        with raw_jsonl_log(self.lines) as path:
            first = run.sync_jsonl_to_postgres(log_path=path, db_url=self.database.db_url)
            second = run.sync_jsonl_to_postgres(log_path=path, db_url=self.database.db_url)
        self.assertEqual((second.inserted, second.skipped_duplicate), (0, first.inserted))

    def test_the_replayed_scenario_reads_back(self) -> None:
        self.assert_scenario(get_review_usefulness(connection=self.database.read_connection))

    def test_a_window_joins_every_run_it_names(self) -> None:
        end = _exited_at(self.lines, _ROUND_ONE_CLOSED)
        read = get_review_usefulness(
            WindowFilters(end=end, repo=REPO),
            connection=self.database.read_connection,
        )
        reviewed = [(review.review_ref, review.batches) for review in read.reviews]
        self.assertEqual(reviewed, [(scenario.REVIEWS[0], 1)], "round one's second recording is past the window")
        joined = [joined_run.invocation for joined_run in read.runs if joined_run.recorded]
        self.assertEqual(joined, list(map(expected.recorded, _ROUND_ONE)))
        self.assertAlmostEqual(read.run_totals.cost.evidence.complete_usd, sum(_ROUND_ONE) / CENTS)
