# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A fixing revision returned by decomposition finishes on its recorded pull request."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.git.measurement.models import FrozenCommit
from orchestrator.workflow.engine import report_delivery
from tests.workflow.stages.fixing import fixing_test_support as fixing, published_gate_support as support
from tests.workflow.stages.fixing.test_late_dispatch import LEASE, MOVED_CANDIDATE, PUSH_BRANCH
from tests.workflow.stages.fixing.test_late_dispatch_publication import (
    MEASURED_CANDIDATE_SHA,
    REPORT_DELIVERY,
    _assert_the_approval_stands,
    _pinned,
    _PublicationTickMixin,
)


class UnderCeilingFixTest(_PublicationTickMixin, unittest.TestCase):
    """The existing PR carries the fix, its report and its review round through recovery."""

    def test_report_and_round_survive_a_lost_handoff(self) -> None:
        self._hand_off_revision(requires_report=True)
        waiting = self._route_to_the_stage(
            self.github, self.issue, branch_ahead_behind=(1, 0), head_shas=(MEASURED_CANDIDATE_SHA,),
        )
        waiting[PUSH_BRANCH].assert_not_called()
        self.assertEqual(_pinned(self.github)[fixing.PARK_REASON], report_delivery.UNDELIVERABLE_REPORT)
        self._restore_report(spends=([fixing.REVIEW_ROUND, 3], ["fixing_round_settled", True]))
        with patch.object(self.github, "set_workflow_label", side_effect=InterruptedError), self.assertRaises(
            InterruptedError,
        ):
            self._publish()
        settled = _pinned(self.github)
        self.assertTrue(settled["developer_report_current"])
        self.assertIsNone(settled.get(REPORT_DELIVERY))
        retry = self._route_to_the_stage(self.github, self.issue)
        retry[PUSH_BRANCH].assert_not_called()
        self._assert_validating(retry, 3, reported_on=[fixing.PR_NUMBER])

    def test_report_free_fix_retries_on_its_pr(self) -> None:
        self._hand_off_revision(requires_report=False)
        self._publish(push=False)
        held = _pinned(self.github)
        self.assertIs(held["late_approved_fix_report"], False)
        self.assertEqual(held[fixing.PARK_REASON], "push_failed")
        _assert_the_approval_stands(self, self.github)
        self._retry_after_relabel()
        landed = self._publish()
        self.assertEqual(landed[PUSH_BRANCH].call_args.kwargs[LEASE], fixing.PR_HEAD_SHA)
        self._assert_validating(landed, 2, reported_on=[])

    def test_checkout_restoration_keeps_the_lease(self) -> None:
        self._hand_off_revision(requires_report=False)
        self._publish(push=False)
        moved = self._route_to_the_stage(
            self.github, self.issue, candidate_commit=FrozenCommit(sha=MOVED_CANDIDATE),
        )
        moved[PUSH_BRANCH].assert_not_called()
        _assert_the_approval_stands(self, self.github)

        pr = self.github.get_pr(fixing.PR_NUMBER)
        pr.head.sha = MOVED_CANDIDATE
        restored = self._publish()
        restored[PUSH_BRANCH].assert_not_called()
        self.assertEqual(pr.head.sha, MOVED_CANDIDATE)
        _assert_the_approval_stands(self, self.github)

    def _hand_off_revision(self, *, requires_report: bool) -> None:
        github, issue = self._frozen(
            label=support.LABEL_DECOMPOSING, additions=support.UNDER_THE_CEILING,
            fix_report_required=requires_report,
        )
        self.github = github
        self.issue = issue
        github.get_pr(fixing.PR_NUMBER).base_branch = "release"
        state = github.read_pinned_state(issue)
        state.set(fixing.REVIEW_ROUND, 2)
        github.write_pinned_state(issue, state)
        handoff = self._route_to_the_stage(github, issue)
        handoff[PUSH_BRANCH].assert_not_called()
        self.assertEqual(github.workflow_label(issue), fixing.FIXING)
        self.assertEqual(_pinned(github)[support.KEY_PUBLISHED_SHA], fixing.PR_HEAD_SHA)

    def _retry_after_relabel(self) -> None:
        notices = len(self.github.posted_comments)
        self.github.apply_foreign_label(self.issue, "workflow:implementing")
        for _ in range(2):
            retry = self._route_to_the_stage(self.github, self.issue)
            retry[PUSH_BRANCH].assert_not_called()
            retry["run_agent"].assert_not_called()
        self.assertFalse(_pinned(self.github).get(report_delivery.OWED_REPORT))
        self.github.apply_foreign_label(self.issue, fixing.FIXING)
        self._publish(push=False)
        self.assertEqual(len(self.github.posted_comments), notices + 1)
        self._assert_restore_notice()

    def _assert_validating(self, stage_mocks, review_round: int, *, reported_on: list[int]) -> None:
        settled = _pinned(self.github)
        self.assertEqual(self.github.workflow_label(self.issue), fixing.VALIDATING)
        self.assertEqual(settled[fixing.REVIEW_ROUND], review_round)
        self.assertEqual(settled[support.KEY_RECEIPT_SHA], MEASURED_CANDIDATE_SHA)
        self.assertEqual(settled[support.KEY_RECEIPT_PR], fixing.PR_NUMBER)
        self.assertIsNone(settled.get(support.KEY_APPROVED_SHA))
        stage_mocks["run_agent"].assert_not_called()
        self.assertEqual(self.github.opened_prs, [])
        self.assertEqual([number for number, _ in self.github.posted_pr_comments], reported_on)

    def _publish(self, *, push=True):
        return self._route_to_the_stage(
            self.github, self.issue, head_shas=(MEASURED_CANDIDATE_SHA,),
            push_branch=self._push_repaired if push else False, fetched_branch_tip=MEASURED_CANDIDATE_SHA,
        )
