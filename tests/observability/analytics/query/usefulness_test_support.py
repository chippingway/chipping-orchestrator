# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The events table a replay of the scenario fills, and what the usefulness read must answer over it.

`StoredEvents` keeps the rows the generic sync inserted through its fake driver,
each the promoted columns, the derived cost and token columns, and the extras
blob exactly as the INSERT carried them, and answers the two scans a usefulness
read issues: the observation scan with the observation rows, oldest first, and
the run scan with the `agent_exit` rows whose stored invocation is some
observation's source -- the decoded objects compared, as JSONB compares them --
each cut to the cells the scan selects. Neither answer applies the window,
repository, or issue: what the SQL binds is asserted apart, and the live test
runs it.

`ScenarioAssertions` holds what the read answers over the scenario
(`usefulness_scenario`), whichever database served it.
"""
from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, replace

from orchestrator.observability.analytics.invocation_identity import (
    RecordedInvocation,
    invocation_fields,
    recorded_invocation,
)
from orchestrator.observability.analytics.query.observation_scans import OBSERVATION_EVENTS
from orchestrator.observability.analytics.query.usefulness_models import (
    CollectionGaps,
    ReviewUsefulness,
    RubricScores,
    RunTotals,
)
from orchestrator.observability.analytics.sync.columns import TABLE_COLUMNS
from orchestrator.observability.usage import cost_evidence as usage_cost
from tests.observability.analytics.query import usefulness_producers as produced, usefulness_scenario as scenario
from tests.observability.analytics.query.query_fake_driver import FakeConnection
from tests.observability.analytics.query.run_rows_test_support import run_cost_cells

OBSERVATION_SCAN = "SELECT event, repo, issue, extras"

RUN_SCAN = "(extras->'invocation')::text"

# Every process the records name, in the order they first name it: all but the
# reviewer whose lines never arrived.
NAMED = (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12)

# The one named process whose run an earlier build recorded with no identity.
UNRECORDED = 6

# Each review, in round order: its batches, the findings it declared, omitted,
# and recorded, its verdict, the processes that answered it, and whether its
# records fall short. Round one was recorded twice, its findings kept once, and
# the review none of whose lines arrived is named by its answer alone.
REVIEWED = (
    (2, 2, 0, 2, "changes_requested", (3, 4), False),
    (1, 2, 0, 2, "changes_requested", (), False),
    (1, 0, 0, 0, "approved", (), False),
    (1, 3, 0, 1, "changes_requested", (9,), True),
    (0, None, None, 0, None, (11,), False),
)

# Each answer, in order: its responder, the round it names, the findings it was
# delivered, the items it scored, and whether its records fall short. The
# answer that wrote no line names no review, and the one to the review none of
# whose lines arrived kept only its second item's score: its count is unknown,
# but that score proves the first item was delivered too.
ANSWERED = (
    (3, scenario.REVIEWS[0], 2, (1, 2), False),
    (4, scenario.REVIEWS[0], 2, (1,), False),
    (6, None, 2, (), False),
    (9, scenario.REVIEWS[3], 3, (1,), True),
    (11, scenario.REVIEWS[4], None, (2,), True),
)

# Every diagnostic, a stray scores line's included though it answers nothing,
# then the ones review batches carry: the approval numbering nothing, and the
# reviewer whose receipt digest failed.
DIAGNOSED = (
    ("finding-assessments", "unrequested"),
    ("finding-assessments", "score_missing"),
    ("finding-assessments", "missing"),
    ("review_batch", "unnumbered"),
    ("review_batch", "parse_failed"),
)

RUBRICS = (
    RubricScores(
        rubric_version=1,
        scores={1: 1, 2: 1, 3: 1, 4: 1, 5: 1},
        responses=4,
        delivered=7,
        unscored=3,
        unknown_delivered=1,
        truncated=1,
        incomplete=2,
    ),
    RubricScores(
        rubric_version=None,
        scores={},
        responses=1,
        delivered=2,
        unscored=2,
        unknown_delivered=0,
        truncated=0,
        incomplete=0,
    ),
)

GAPS = CollectionGaps(
    orphan_reviews=1,
    incomplete_reviews=1,
    incomplete_responses=2,
    unlinked_responses=1,
    unreferenced_batches=1,
    unreadable=1,
    unsupported=1,
)

# Every named run but one is recorded, and their ordinals sum to 62: a cent
# and a second for each, beside the same token counts apiece.
RECORDED_RUNS = len(NAMED) - 1

_ORDINAL_SUM = 62

# What the runs fold to, their cost apart: one failed and one timed out.
TOTALS = RunTotals(
    invocations=len(NAMED),
    total_tokens=RECORDED_RUNS * (produced.INPUT_TOKENS + produced.OUTPUT_TOKENS),
    unknown_token_runs=0,
    duration_s=_ORDINAL_SUM,
    failed_runs=1,
    timed_out_runs=1,
)

TOTAL_USD = _ORDINAL_SUM / produced.CENTS

# The input and output counts each run states: every joined run its own, the
# unjoined one none.
_RUN_COUNTERS = frozenset((
    (True, produced.INPUT_TOKENS, produced.OUTPUT_TOKENS),
    (False, None, None),
))

_EXTRAS = "extras"

# The cells of an observation row the observation scan selects, in its order.
_SCANNED_CELLS = ("event", "repo", "issue", _EXTRAS)

# The run's own cells the run scan selects behind its cost and identity.
_RUN_FIELDS = ("agent_role", "duration_s", "exit_code", "timed_out", "total_tokens", "input_tokens", "output_tokens")


def recorded(ordinal: int) -> RecordedInvocation:
    """The identity the records of the process charged `ordinal` read back as."""
    return recorded_invocation(invocation_fields(produced.invocation(ordinal)))


@dataclass(frozen=True)
class StoredEvents:
    """The rows a sync inserted, in insertion order, each keyed by the column the INSERT filled."""

    rows: tuple[dict, ...]

    @classmethod
    def inserted(cls, inserts: list[tuple[str, tuple]]) -> StoredEvents:
        """The rows of a sync fake connection's `inserts`."""
        names = (*TABLE_COLUMNS, _EXTRAS, "source_path", "source_line", "content_hash")
        rows = []
        for _sql, cells in inserts:
            rows.append(dict(zip(names, cells, strict=True)))
        return cls(tuple(rows))

    def connection(self) -> FakeConnection:
        """A connection answering each scan from these rows."""
        observations = [row for row in self.rows if row["event"] in OBSERVATION_EVENTS]
        observed = sorted(observations, key=lambda row: row["ts"])
        sources = [row[_EXTRAS].get("source") for row in observed]
        joined = [_run_cells(row) for row in self.rows if _joins(row, sources)]
        scanned = tuple(
            tuple(row[name] for name in _SCANNED_CELLS)
            for row in observed
        )
        return FakeConnection(rows_for={OBSERVATION_SCAN: scanned, RUN_SCAN: tuple(joined)})


class ScenarioAssertions(unittest.TestCase):
    """What the read answers over the scenario's replay."""

    def assert_scenario(self, read: ReviewUsefulness) -> None:
        self.assert_reviews(read)
        self.assert_answers(read)
        self.assertEqual(read.rubrics, RUBRICS)
        self.assertEqual(read.gaps, GAPS)
        self.assert_runs(read)

    def assert_reviews(self, read: ReviewUsefulness) -> None:
        """Each round apart, a finding reading as an earlier round's included, each beside the task it reviewed."""
        self.assertEqual([review.review_ref for review in read.reviews], list(scenario.REVIEWS))
        self.assertEqual(list(map(_reviewed, read.reviews)), list(REVIEWED))
        first_round, second_round = read.reviews[:2]
        self.assertEqual(first_round.reviewers, (recorded(2),), "a repeated recording names its reviewer once")
        first, repeated = first_round.findings[0], second_round.findings[0]
        self.assertEqual(first.text, repeated.text)
        self.assertNotEqual(first.finding_ref, repeated.finding_ref)
        tasks = [len(review.snapshots) for review in read.reviews]
        self.assertEqual(tasks, [1, 1, 1, 1, 0], "the review with no batch names no task")
        self.assertIsNone(read.reviews[-1].task_ref, "with nothing of a review arrived, its report's stamp is unknown")
        self.assertEqual(
            {(review.repo, review.issue) for review in read.reviews},
            {(produced.REPO, produced.ISSUE)},
            "each review is scoped to the repository and issue its rows were stored under",
        )

    def assert_answers(self, read: ReviewUsefulness) -> None:
        """Each answer by its responder, a repeated one included, and every diagnostic beside them."""
        self.assertEqual(list(map(_answered, read.responses)), list(ANSWERED))
        repeated = read.responses[1]
        cut = repeated.scores[0].explanation
        self.assertTrue(cut.truncated)
        self.assertEqual(cut.chars, len(scenario.LONG_EXPLANATION))
        diagnosed = [(diagnostic.kind, diagnostic.category) for diagnostic in read.diagnostics]
        self.assertEqual(diagnosed, list(DIAGNOSED))
        self.assertEqual({diagnostic.task_ref for diagnostic in read.diagnostics}, {produced.TASK_REF})
        self.assertEqual(read.snapshots[0].description.text, scenario.DESCRIPTION)
        self.assertEqual(
            {response.task_ref for response in read.responses},
            {read.snapshots[0].task_ref},
            "every answer names its run's task snapshot, the answer to a review none of whose lines arrived included",
        )

    def assert_runs(self, read: ReviewUsefulness) -> None:
        """Each named process listed once and folded once, the one with no identified run stating nothing."""
        listed = [run.invocation for run in read.runs]
        self.assertEqual(listed, list(map(recorded, NAMED)))
        unrecorded = [run.invocation for run in read.runs if not run.recorded]
        self.assertEqual(unrecorded, [recorded(UNRECORDED)])
        counted = {(run.recorded, run.input_tokens, run.output_tokens) for run in read.runs}
        self.assertEqual(counted, _RUN_COUNTERS, "each joined run keeps its own input and output counts")
        totals = read.run_totals
        self.assertEqual(totals.cost.complete_runs, totals.recorded)
        self.assertEqual(totals.recorded, RECORDED_RUNS)
        self.assertAlmostEqual(totals.cost.evidence.complete_usd, TOTAL_USD)
        self.assertEqual(totals.cost.evidence.basis, usage_cost.CLI_REPORTED)
        self.assertEqual(replace(totals, cost=TOTALS.cost), TOTALS)


def _joins(row: dict, sources: list) -> bool:
    named = row[_EXTRAS].get("invocation")
    return row["event"] == "agent_exit" and named in sources


def _run_cells(row: dict) -> tuple:
    """A run row as the run scan selects it: cost cells, identity as Postgres renders it, then the run's own cells."""
    extras = row[_EXTRAS]
    cost = usage_cost.CostEvidence.from_dict(extras.get(usage_cost.COST_EVIDENCE))
    identity = json.dumps(extras["invocation"])
    own = tuple(row[name] for name in _RUN_FIELDS)
    return (*run_cost_cells(cost), identity, *own)


def _reviewed(review) -> tuple:
    responders = tuple(response.responder.ordinal for response in review.responses)
    counts = (review.batches, review.declared, review.omitted, len(review.findings))
    return (*counts, review.verdict, responders, review.incomplete)


def _answered(response) -> tuple:
    positions = tuple(score.position for score in response.scores)
    return (response.responder.ordinal, response.review_ref, response.delivered, positions, response.incomplete)
