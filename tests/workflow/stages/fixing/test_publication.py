# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Changes to a held fix while its reported commit is being prepared for push."""
from __future__ import annotations

import unittest
from contextlib import ExitStack, contextmanager
from functools import partial
from unittest.mock import Mock, patch

from orchestrator import config
from orchestrator.git import push_questions
from orchestrator.git.verification import status
from orchestrator.git.worktrees import creation, evidence, models as worktree_models, naming
from orchestrator.workflow.engine import report_delivery, report_delivery_state
from tests.workflow import drift_reports, fix_reports, git_owners, interleaving, observation_support
from tests.workflow.fixtures import LABEL_FIXING, LABEL_VALIDATING

ISSUE = 1_794
PR = 17_940
PUSH_BRANCH = "_push_branch"
REVIEW_ROUND = "review_round"

# The report a human posted on the pull request, which the resumed round verifies.
VERIFIED_REPORT = "### Report\n\nEvery case the reviewer named is covered; the suite passes."

# What lands while the push re-reads that report: a withdrawal of it from the
# pinned comment, a merge of the pull request, and loose work in the tree.
WITHDRAWN = "withdrawn"
MERGED = "merged"
DIRTIED = "dirtied"

# Each of those, landing alone or with the verified comment edited during the
# same read, which the read then refuses.
READ_MOVES = tuple(
    (road, edited) for road in (WITHDRAWN, MERGED, DIRTIED) for edited in (False, True)
)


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


class VerifiedReportReadTest(unittest.TestCase, fix_reports._FixReportMixin):
    """What moves while the push re-reads its VERIFIED report is read behind that request."""

    def test_a_move_during_the_report_read_holds(self) -> None:
        # The push's last question re-reads the verified comment first, and
        # only behind that request asks whether the pinned report still
        # stands, the pull request is open, and the tree is clean -- so a
        # withdrawal, a merge, or loose work landing during it refuses the
        # push with the lease unchanged, the round unspent. A read that also
        # finds the comment edited decides its refusal behind the same
        # questions: nothing parks over the move, and a withdrawal survives.
        for road, edited in READ_MOVES:
            with self.subTest(road=road, edited=edited):
                self.seeded(ISSUE, PR, LABEL_VALIDATING)
                self.requested_fix("Which cases should the report explain?")
                fix_reports.replied(self)
                comment = fix_reports.published_report(self, VERIFIED_REPORT)
                mocks = self.parked_resume(
                    fix_reports.verified(PR, comment.id, VERIFIED_REPORT), **drift_reports.STRANDED,
                    push_branch=partial(self._asks_past_the_read, road, comment if edited else None),
                )
                mocks[PUSH_BRANCH].assert_called_once()
                self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)
                pinned = self.pinned()
                self.assertEqual(pinned[REVIEW_ROUND], 0)
                self.assertNotEqual(pinned.get("park_reason"), report_delivery.UNDELIVERABLE_REPORT)
                if road == WITHDRAWN:
                    self.assertTrue(pinned[report_delivery.UNREPORTED_WORK])
                    self.assertIsNone(pinned.get("developer_report_delivery"))

    def _asks_past_the_read(self, road: str, edited, *_args, **_kwargs) -> None:
        """The push's final question, with `road` landing as each re-read of the report returns.

        An `edited` comment is also edited during that read, so the read refuses it.
        """
        with ExitStack() as during:
            moves = {
                WITHDRAWN: partial(_withdraws, self),
                MERGED: partial(setattr, self.pull_request, "merged", True),
                DIRTIED: partial(during.enter_context, patch.object(
                    status, "_worktree_status", return_value=status._WorktreeStatus(1, ("loose.txt",)),
                )),
            }
            move = moves[road]
            if edited is not None:
                move = partial(_edits_then, edited, move)
            reads = interleaving._RacesPastTheStep(self.github._report_thread, move)
            during.enter_context(patch.object(self.github, "_report_thread", side_effect=reads))
            push_questions._asks()
        self.fail("The push went out past a move during its report read")



class ReportDecisionTest(observation_support.ObservedCloseCase, unittest.TestCase, fix_reports._FixReportMixin):
    """The read ahead of the size gate, and the checkout a refusal is decided over."""

    def setUp(self) -> None:
        self._fresh_process()
        self.seeded(ISSUE, PR, LABEL_VALIDATING)
        self.requested_fix("Which cases should the report explain?")
        fix_reports.replied(self)
        self.report = fix_reports.published_report(self, VERIFIED_REPORT)

    def test_a_withdrawal_during_the_first_read_holds(self) -> None:
        # The read ahead of the size gate accepts the report, and an operator
        # withdraws it from the pinned comment during that read. Measured or
        # not, the gate writes its records from the state read before it, so
        # the pin is proved unmoved first: the push holds, nothing is written
        # back over the withdrawal, and the round stays unspent.
        for measured in (False, True):
            with self.subTest(measured=measured):
                self.setUp()
                first = interleaving._RacesPastTheCall(self.github._report_thread, 1, partial(_withdraws, self))
                with ExitStack() as during:
                    during.enter_context(patch.object(self.github, "_report_thread", side_effect=first))
                    during.enter_context(patch.object(config, "DECOMPOSE", measured))
                    mocks = self.parked_resume(self._verified(), **drift_reports.STRANDED)
                mocks[PUSH_BRANCH].assert_not_called()
                self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)
                pinned = self.pinned()
                self.assertEqual(pinned[REVIEW_ROUND], 0)
                self.assertTrue(pinned.get(report_delivery.UNREPORTED_WORK))
                self.assertIsNone(pinned.get("developer_report_delivery"))

    def test_a_refusal_proves_the_checkout_first(self) -> None:
        # The last read finds the report edited, and the checkout switched off
        # the issue's branch at the same commit during it, so HEAD and the
        # clean tree read as they did. The refusal is decided over a proved
        # checkout only: the proof refuses (`naming.BranchRefused`, which the
        # dispatcher answers by abandoning the handler), with nothing pushed
        # and no report park taken over a tree that is not the issue's.
        with self.assertRaises(naming.BranchRefused):
            self.parked_resume(self._verified(), **drift_reports.STRANDED, push_branch=self._switched_during_the_read)
        self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)
        self.assertNotEqual(self.pinned().get("park_reason"), report_delivery.UNDELIVERABLE_REPORT)

    def test_a_close_during_the_refusal_proof_holds(self) -> None:
        # The last read finds the report edited, and a poll latches the issue
        # closed while the refusal proves the checkout. The close is asked
        # behind that proof, as it is behind an accepted report: the push
        # holds, and no report park is taken on an issue being closed.
        self.parked_resume(self._verified(), **drift_reports.STRANDED, push_branch=self._closed_during_the_proof)
        self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)
        self.assertNotEqual(self.pinned().get("park_reason"), report_delivery.UNDELIVERABLE_REPORT)

    def _closed_during_the_proof(self, spec, *_args, **_kwargs) -> None:
        """The push's final question, with the report edited and a close latched during the refusal's proof."""
        latch = partial(self._latch_close, spec.slug, self.issue.number)
        closes = interleaving._RacesPastTheStep(creation._proven_checkout, latch)
        with patch.object(creation, "_proven_checkout", side_effect=closes):
            _edits_then(self.report, push_questions._asks)
        self.fail("The push went out over a report edited since it was verified")

    def _switched_during_the_read(self, *_args, **_kwargs) -> None:
        """The push's final question, with the report edited and the checkout switched as it is re-read."""
        with ExitStack() as during:
            identity = during.enter_context(
                patch.object(evidence, "_checkout_identity", return_value=worktree_models.ProbeAnswer.CONFIRMED),
            )
            switch = partial(setattr, identity, "return_value", worktree_models.ProbeAnswer.REFUTED)
            switched = partial(_edits_then, self.report, switch)
            reads = interleaving._RacesPastTheStep(self.github._report_thread, switched)
            during.enter_context(patch.object(self.github, "_report_thread", side_effect=reads))
            push_questions._asks()
        self.fail("The push went out over a checkout switched during its report read")

    def _verified(self) -> str:
        """The resumed round's reply, verifying the report posted on the pull request."""
        return fix_reports.verified(PR, self.report.id, self.report.body)


def _withdraws(case) -> None:
    """An operator withdraws the report from the pinned comment."""
    state = case.github._pinned[case.issue.number]
    report_delivery_state.clear_delivered_report(state)
    state.set(report_delivery.UNREPORTED_WORK, True)


def _edits_then(comment, move) -> None:
    """A human edits the verified `comment`, then `move` lands."""
    comment.body = f"{comment.body}\n\nEdited."
    move()
