# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the review usefulness read answers over lines the producers wrote, synced by the generic sync.

The scenario's lines (`usefulness_scenario`) are replayed twice through
`sync_jsonl_to_postgres` and read back after each replay from the rows it
inserted: the second replay inserts nothing, so the read answers the same.
Over them the read links each review round, a repeated answer and a finding
reading as an earlier round's included, scores them by rubric version beside
their delivered and unscored counts, counts what could not be linked, and
folds each process the records name once. What a database must apply -- the
window, repository, issue, and the identity join -- is bound into both scans,
and the live test runs it.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.observability.analytics.observations import bounds, findings, records
from orchestrator.observability.analytics.query import observation_scans
from orchestrator.observability.analytics.query.filters import WindowFilters
from orchestrator.observability.analytics.query.usefulness_models import ReviewUsefulness
from orchestrator.observability.analytics.query.usefulness_reads import get_review_usefulness
from tests.observability.analytics.observations.observation_test_support import SinkCase
from tests.observability.analytics.query import (
    query_fake_driver as fakes,
    usefulness_producers as produced,
    usefulness_scenario as scenario,
    usefulness_test_support as expected,
)
from tests.observability.analytics.query.query_test_support import configured_db_url
from tests.observability.analytics.sync import sync_fake_driver, sync_test_support

_START = produced.START

_END = produced.START + produced.STEP

# A selection holding one current task snapshot, which names no process.
_ONE_SNAPSHOT = (
    (
        records.TASK_SNAPSHOT_EVENT, produced.REPO, produced.ISSUE,
        {"observation_version": observation_scans.READ_VERSION},
    ),
)

# The duration a second record of one run states, apart from the first's.
_SECOND_DURATION = 99.0

_ONE_FINDING = f"1. {scenario.REPEATED_FINDING}\n"

# The receipt each short replay below records its review under.
_REVIEW = scenario.REVIEWS[0]

# One finding longer than a record keeps, so recovering it needs its pull request.
_CLIPPED_TEXT = "x" * (bounds.FINDING_CHARS + 1)

_CLIPPED_FINDING = f"1. {_CLIPPED_TEXT}\n"

# A review batch line as the sink writes it, which a lost append leaves out.
_BATCH_LINE = '"event": "review_batch"'

# The review whose batch was lost: no batch, its one finding, and its answer.
_ORPHANED = ((produced.REPO, 0, 1, (produced.REPO,)),)

# The subject a change request was delivered with: the head and pull request reviewed.
_SUBJECT = (produced.HEAD, produced.PR_NUMBER)

# A repository and a fork of it, each recording the same receipt.
_REPOS = ("example/original", "example/fork")

# Each repository's own review: one batch and one finding, answered from it.
_PER_REPO = tuple((name, 1, 1, (name,)) for name in _REPOS)

# The review a failed recording and its retry make: two batches, one finding,
# and one answer.
_RETRIED = ((produced.REPO, 2, 1, (produced.REPO,)),)

# The diagnostic a reviewer's failed reading leaves on its batch, by the
# process charged 2, beside the review that batch names.
_PARSE_FAILED = (2, "review_batch", "parse_failed", _REVIEW)


def _read(table: sync_fake_driver.FakeConnection) -> ReviewUsefulness:
    """The read over the rows the sync inserted into `table`."""
    stored = expected.StoredEvents.inserted(table.inserts)
    with configured_db_url():
        return get_review_usefulness(connection=stored.connection().as_read_connection)


def _replayed(lines: list[str]) -> ReviewUsefulness:
    """The read over `lines`, synced once."""
    table = sync_fake_driver.FakeConnection()
    with sync_test_support.raw_jsonl_log(lines) as path:
        sync_test_support.run_sync(path, table)
    return _read(table)


def _failed_reading():
    """A reviewer's reading of its feedback raising, as a failed parse step would."""
    return patch.object(findings, "read_findings", side_effect=RuntimeError("reading failed"))


def _scoped(review) -> tuple:
    """A review's repository, its batches and findings, and the repository of each process that answered it."""
    answered = tuple(response.responder.repo for response in review.responses)
    return review.repo, review.batches, len(review.findings), answered


def _located(diagnostic) -> tuple:
    """A diagnostic's process, kind, and category, and the review it names."""
    return diagnostic.source.ordinal, diagnostic.kind, diagnostic.category, diagnostic.review_ref


class ReplayedScenarioTest(SinkCase, expected.ScenarioAssertions):
    """Producer-shaped lines, synced, read back linked and counted once."""

    def test_a_replay_reads_back_the_same_records(self) -> None:
        table = sync_fake_driver.FakeConnection()
        with sync_test_support.raw_jsonl_log(scenario.produced_lines(produced.ProducedLog(self.path))) as path:
            first = sync_test_support.run_sync(path, table)
            read = _read(table)
            second = sync_test_support.run_sync(path, table)
        self.assertEqual((second.inserted, second.skipped_duplicate), (0, first.inserted))
        self.assertEqual((first.skipped_malformed, second.skipped_malformed), (1, 1), "the torn line is skipped")
        self.assertEqual(_read(table), read, "the second replay leaves what the read answers unchanged")
        self.assert_scenario(read)

    def test_a_run_recorded_twice_is_joined_once(self) -> None:
        log = produced.ProducedLog(self.path)
        log.snapshot(1, scenario.DESCRIPTION)
        log.exited(1, scenario.IMPLEMENTER)
        log.copied(-1, duration_s=_SECOND_DURATION)
        read = _replayed(log.lines)
        self.assertEqual([run.duration_s for run in read.runs], [1.0], "the first record of the run is kept")
        self.assertEqual((read.run_totals.invocations, read.run_totals.duration_s), (1, 1.0))

    def test_a_malformed_snapshot_names_its_task(self) -> None:
        log = produced.ProducedLog(self.path)
        log.snapshot(1, "")
        log.review(2, _REVIEW, _ONE_FINDING)
        read = _replayed(log.lines)
        self.assertEqual([review.task_ref for review in read.reviews], [produced.TASK_REF])
        stamped = [(diagnostic.kind, diagnostic.task_ref) for diagnostic in read.diagnostics]
        self.assertEqual(stamped, [("task-snapshot", produced.TASK_REF)], "the refused snapshot keeps its task")

    def test_an_orphan_review_keeps_its_subject(self) -> None:
        log = produced.ProducedLog(self.path)
        log.snapshot(1, scenario.DESCRIPTION)
        log.review(2, _REVIEW, _CLIPPED_FINDING)
        log.assess(3, _REVIEW, 1, scenario.ONE_SCORE)
        kept = [line for line in log.lines if _BATCH_LINE not in line]
        read = _replayed(kept)
        self.assertEqual(tuple(map(_scoped, read.reviews)), _ORPHANED)
        review = read.reviews[0]
        clipped = review.findings[0].text
        self.assertTrue(clipped.truncated, "the finding survives cut, its pull request the way back to it")
        self.assertEqual(len(review.snapshots), 1, "the surviving finding names the task")
        self.assertEqual((review.head, review.pr_number), _SUBJECT, "the score records what was reviewed")

    def test_one_receipt_in_two_repos_is_two_reviews(self) -> None:
        log = produced.ProducedLog(self.path)
        for repo in _REPOS:
            with patch.object(produced, "REPO", repo):
                log.review(2, _REVIEW, _ONE_FINDING)
                log.assess(3, _REVIEW, 1, scenario.ONE_SCORE)
        read = _replayed(log.lines)
        self.assertEqual(tuple(map(_scoped, read.reviews)), _PER_REPO)
        self.assertEqual([response.delivered for response in read.responses], [1, 1])

    def test_a_failed_batch_is_an_incomplete_review(self) -> None:
        log = produced.ProducedLog(self.path)
        with _failed_reading():
            log.review(2, _REVIEW, _ONE_FINDING)
        read = _replayed(log.lines)
        self.assertEqual(list(map(_located, read.diagnostics)), [_PARSE_FAILED])
        self.assertEqual(len(read.reviews), 1)
        review = read.reviews[0]
        self.assertEqual(review.diagnostics, read.diagnostics, "the review lists its batch's diagnostics")
        self.assertEqual((review.declared, review.incomplete), (None, True))
        self.assertEqual(read.gaps.incomplete_reviews, 1)

    def test_a_retry_supplies_the_failed_count(self) -> None:
        log = produced.ProducedLog(self.path)
        with _failed_reading():
            log.review(2, _REVIEW, _ONE_FINDING)
        log.review(3, _REVIEW, _ONE_FINDING)
        log.assess(4, _REVIEW, 1, scenario.ONE_SCORE)
        read = _replayed(log.lines)
        self.assertEqual(tuple(map(_scoped, read.reviews)), _RETRIED)
        review = read.reviews[0]
        self.assertEqual((review.declared, review.incomplete), (1, False))
        self.assertEqual(list(map(_located, review.diagnostics)), [_PARSE_FAILED])
        self.assertEqual([rubric.responses for rubric in read.rubrics], [1])
        rubric = read.rubrics[0]
        delivered = (read.responses[0].delivered, rubric.delivered, rubric.unknown_delivered)
        self.assertEqual(delivered, (1, 1, 0), "the retry's count is what the answer was delivered")


class ReadScopeTest(unittest.TestCase):
    """Which scans a read issues, and what it binds into them."""

    def test_an_unconfigured_database_reads_nothing(self) -> None:
        with configured_db_url(None):
            read = get_review_usefulness(connection=fakes.FakeConnect().as_read_connection)
        self.assertEqual(read, ReviewUsefulness())

    def test_no_observation_skips_the_run_scan(self) -> None:
        conn = fakes.FakeConnection()
        with configured_db_url():
            read = get_review_usefulness(connection=conn.as_read_connection)
        self.assertEqual(read, ReviewUsefulness())
        self.assertEqual(len(conn.executed), 1)

    def test_both_scans_bind_the_selection(self) -> None:
        conn = fakes.FakeConnection(rows_for={expected.OBSERVATION_SCAN: _ONE_SNAPSHOT})
        with configured_db_url():
            get_review_usefulness(
                WindowFilters(start=_START, end=_END, repo=produced.REPO, issue=produced.ISSUE),
                connection=conn.as_read_connection,
            )
        observed, joined = conn.executed
        self.assertIn(expected.RUN_SCAN, joined[0])
        self.assertEqual(joined[1], observed[1], "the run scan joins the records the observation scan reads")
        bound = (_START, _END, produced.REPO, produced.ISSUE, *observation_scans.OBSERVATION_EVENTS)
        self.assertCountEqual(observed[1], bound)
        self.assertNotIn("stage", observed[0])

    def test_an_event_or_stage_selection_is_refused(self) -> None:
        # The read pins the observation events it scans, so a selection of
        # events or stages names nothing it could honour; it is refused before
        # any connection is dialed.
        for filters in (WindowFilters(events=["agent_exit"]), WindowFilters(stages=[])):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                get_review_usefulness(filters, connection=fakes.FakeConnect().as_read_connection)

    def test_the_read_version_is_the_writers(self) -> None:
        self.assertEqual(observation_scans.READ_VERSION, records.OBSERVATION_VERSION)


if __name__ == "__main__":
    unittest.main()
