# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Changes to a held fix while its reported commit is being prepared for push."""
from __future__ import annotations

import unittest
from contextlib import contextmanager
from functools import partial
from unittest.mock import Mock, patch

from orchestrator.git import push_questions
from orchestrator.workflow.engine import report_delivery, report_delivery_state
from tests.workflow import drift_reports, fix_reports, git_owners, interleaving
from tests.workflow.fixtures import LABEL_FIXING, LABEL_VALIDATING

ISSUE = 1_794
PR = 17_940
PUSH_BRANCH = "_push_branch"
REVIEW_ROUND = "review_round"


class FixPublicationTest(unittest.TestCase, fix_reports._FixReportMixin):
    """The push transport asks again after its preparation and before sending anything."""

    def setUp(self) -> None:
        self.seeded(ISSUE, PR, LABEL_VALIDATING)
        self.requested_fix("Which cases should the report explain?")
        fix_reports.replied(self)

    def test_a_moved_fix_stays_unpublished(self) -> None:
        moved = Mock(return_value=drift_reports.STRANDED_HEAD)
        self._refused_during_preparation(git_owners.seam_patch("_head_sha", moved))

    def test_a_withdrawn_report_holds_the_fix(self) -> None:
        self._refused_during_preparation(self._withdrawn_report())
        self.assertTrue(self.pinned()[report_delivery.UNREPORTED_WORK])

    def test_a_merge_during_the_final_report_read(self) -> None:
        merge = partial(setattr, self.pull_request, "merged", True)
        merges = interleaving._RacesPastTheStep(self.github.read_pinned_state, merge)
        self._refused_during_preparation(patch.object(self.github, "read_pinned_state", side_effect=merges))

    def _refused_during_preparation(self, change) -> None:
        mocks = self.parked_resume(
            fix_reports.reported(), **drift_reports.STRANDED, push_branch=partial(self._prepare_push, change),
        )
        mocks[PUSH_BRANCH].assert_called_once()
        self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)
        self.assertEqual(self.github.label_history[-1], (ISSUE, LABEL_FIXING))
        self.assertEqual(self.pinned()[REVIEW_ROUND], 0)

    def _prepare_push(self, change, *_args, **_kwargs) -> None:
        with change:
            push_questions._asks()
        self.fail("The changed fix reached git push")

    @contextmanager
    def _withdrawn_report(self):
        """An operator edits the existing pinned comment while the transport prepares the push."""
        state = self.github._pinned[self.issue.number]
        report_delivery_state.clear_delivered_report(state)
        state.set(report_delivery.UNREPORTED_WORK, True)
        yield
