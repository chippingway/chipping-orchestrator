# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The direct-invocation driver: what a tick called without a scheduler runs.

It runs one issue at a time on the caller's thread, in the order the
enumeration yields them, whatever `parallel_limit` the spec carries. It
streams that enumeration, so a failure part-way through keeps what was already
yielded, and it isolates each issue, so one raising handler stops none of the
others.
"""
from __future__ import annotations

import dataclasses
import threading
import unittest
from unittest.mock import MagicMock, patch

from orchestrator.workflow.engine import issue_processing as _issue_processing, tick
from tests.support.fakes import FakeGitHubClient, make_issue
from tests.workflow.engine.dispatch_scheduler_workers import patch_base_refresh
from tests.workflow.fixtures import LABEL_IMPLEMENTING
from tests.workflow.repo_values import _TEST_SPEC

_ISSUES = (1, 2, 3)

_FAILING_ISSUE = 2

# The default limit, and one the scheduler would read as room for every issue
# at once: a direct tick runs the same way at both.
_LIMITS = (1, len(_ISSUES))

_WORKFLOW_LOG = "orchestrator.workflow"

# What the isolated failure is reported as.
_FAILED_LINE = f"issue=#{_FAILING_ISSUE} processing failed"


class _ProcessRecorder:
    """Stands in for `_process_issue`, noting each issue it ran and on which thread."""

    def __init__(self, *, failing: int | None = None) -> None:
        self.processed: list[int] = []
        self.thread_ids: set[int] = set()
        self._failing = failing

    def __call__(self, _gh, _spec, issue, **_route) -> None:
        self.thread_ids.add(threading.get_ident())
        if issue.number == self._failing:
            raise RuntimeError(f"simulated issue #{issue.number} failure")
        self.processed.append(issue.number)


def _seeded() -> FakeGitHubClient:
    """A repository carrying one open `implementing` issue per number."""
    return FakeGitHubClient([make_issue(number, label=LABEL_IMPLEMENTING) for number in _ISSUES])


def _yields_two_then_fails(github: FakeGitHubClient):
    """An enumeration whose pagination breaks after its first two issues."""
    yield github.get_issue(_ISSUES[0])
    yield github.get_issue(_ISSUES[1])
    raise RuntimeError("simulated pagination failure")


class DirectTickTest(unittest.TestCase):
    """A tick with no scheduler is the sequential driver, and nothing else."""

    def test_runs_in_order_on_the_caller_thread(self) -> None:
        # The issues the enumeration yields are dispatched on the caller's
        # own client, so none of them is handed a worker client.
        for limit in _LIMITS:
            with self.subTest(parallel_limit=limit):
                github = _seeded()
                recorder = _ProcessRecorder()
                clone = MagicMock()

                with (
                    patch.object(github, "_for_worker_thread", clone),
                    patch_base_refresh(),
                    patch.object(_issue_processing, "_process_issue", side_effect=recorder),
                ):
                    tick.tick(github, dataclasses.replace(_TEST_SPEC, parallel_limit=limit))

                self.assertEqual(recorder.processed, list(_ISSUES))
                self.assertEqual(recorder.thread_ids, {threading.get_ident()})
                clone.assert_not_called()

    def test_streams_past_an_enumeration_failure(self) -> None:
        # The failure itself reaches the per-repo boundary in
        # `runtime.ticks.tick_one_repo`; materializing the enumeration first
        # would have lost the two issues it yielded before raising.
        github = _seeded()
        recorder = _ProcessRecorder()

        with (
            patch.object(github, "list_pollable_issues", lambda: _yields_two_then_fails(github)),
            patch_base_refresh(),
            patch.object(_issue_processing, "_process_issue", side_effect=recorder),
            self.assertRaises(RuntimeError),
        ):
            tick.tick(github, _TEST_SPEC)

        self.assertEqual(recorder.processed, list(_ISSUES[:2]))

    def test_a_raising_issue_does_not_stop_the_rest(self) -> None:
        github = _seeded()
        recorder = _ProcessRecorder(failing=_FAILING_ISSUE)

        with (
            patch_base_refresh(),
            patch.object(_issue_processing, "_process_issue", side_effect=recorder),
            self.assertLogs(_WORKFLOW_LOG, level="ERROR") as logged,
        ):
            tick.tick(github, _TEST_SPEC)
            said = list(logged.output)

        self.assertEqual(recorder.processed, [1, 3])
        self.assertTrue(any(_FAILED_LINE in line for line in said), said)


if __name__ == "__main__":
    unittest.main()
