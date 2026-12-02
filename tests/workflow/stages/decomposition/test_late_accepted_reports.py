# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A size-approved fix stays local until a current report and an open publication authorize the push."""
from __future__ import annotations

from functools import partial
from unittest.mock import patch

from orchestrator.git import push_questions
from orchestrator.git.worktrees import evidence
from orchestrator.github.pinned_state import PinnedEdit
from orchestrator.workflow.engine import report_binding, report_settlement_state
from tests.workflow.interleaving import _RacesPastTheStep
from tests.workflow.observation_support import ObservedCloseCase
from tests.workflow.stages.decomposition.late_accepted_support import (
    LABEL_DECOMPOSING,
    _AcceptedCheckoutCase,
)
from tests.workflow.stages.decomposition.late_published_support import restore_fix_report

KEY_APPROVED_SHA = "late_approved_sha"
KEY_PUBLISHED_SHA = "implementing_published_sha"
UNREPORTED_WORK = "developer_report_unreported_work"
REPORT_DELIVERY = "developer_report_delivery"


class AcceptedFixReportTest(_AcceptedCheckoutCase):
    """The recorded size decision stands while its fixing publication is held for a report."""

    def test_report_withdrawn_before_approval(self) -> None:
        self.issue = self._accepted(fix_report_required=True)
        restore_fix_report(self.gh, self.issue, self.repo.published)
        state = self.gh.read_pinned_state(self.issue)
        state.state_data.pop(REPORT_DELIVERY)
        self.gh.write_pinned_state(self.issue, state)

        self._adjudicated(self.issue)

        self.push.assert_not_called()
        held = self.gh.read_pinned_state(self.issue)
        self.assertTrue(held.get("late_approved_fix_report"))
        self._assert_report_notice(held)

    def test_withdrawn_report_holds_size_approval(self) -> None:
        self.issue = self._accepted()
        restore_fix_report(self.gh, self.issue, self.repo.published)
        self.push.side_effect = self._withdraw_at_push
        self._adjudicated(self.issue)
        self._assert_still_held()
        restore_fix_report(self.gh, self.issue, self.repo.published)
        self.push.side_effect = self._checked_push
        self._adjudicated(self.issue)
        self.assertEqual(self.gh.workflow_label(self.issue), "workflow:fixing")
        self.assertFalse(self.gh.pinned_data(self.issue.number).get("awaiting_human"))

    def _assert_still_held(self) -> None:
        self.push.assert_called_once()
        self.push.reset_mock(side_effect=True)
        self._adjudicated(self.issue)
        self.push.assert_not_called()
        held = self.gh.read_pinned_state(self.issue)
        self.assertTrue(held.get(UNREPORTED_WORK))
        self.assertEqual(self.gh.workflow_label(self.issue), LABEL_DECOMPOSING)
        self.assertEqual(held.get("late_cycle_id"), self.generation.cycle_id)
        self.assertIsNone(held.get(KEY_PUBLISHED_SHA))
        self._assert_report_notice(held)

    def _assert_report_notice(self, held) -> None:
        self.assertTrue(held.get("awaiting_human"))
        notices = [body for _, body in self.gh.posted_comments if "developer report" in body]
        self.assertEqual(len(notices), 1)
        self.assertIn(self.repo.published, notices[0])
        comments = list(self.gh.posted_comments)
        self._adjudicated(self.issue)
        self.assertEqual(self.gh.posted_comments, comments)
        approved = self.gh.pinned_data(self.issue.number)[KEY_APPROVED_SHA]
        self.assertEqual(approved, self.repo.published)

    def _withdraw_at_push(self, *_args, **_kwargs) -> None:
        state = self.gh.read_pinned_state(self.issue)
        state.set(REPORT_DELIVERY, None)
        state.set(UNREPORTED_WORK, True)
        self.gh.write_pinned_state(self.issue, state)
        push_questions._asks()
        self.fail("the withdrawn report authorized a push")

    def _checked_push(self, *_args, **_kwargs) -> bool:
        push_questions._asks()
        return True


class PublishedFixReportTest(_AcceptedCheckoutCase):
    """An operator's push can reach the PR while adjudication is waiting for its report."""

    def test_operator_push_waits_for_the_fix_report(self) -> None:
        self.issue = self._accepted(fix_report_required=True)
        self._adjudicated(self.issue)
        self.pull_request.head.sha = self.repo.published
        self._assert_park_survives()
        restore_fix_report(self.gh, self.issue, self.generation.publication.published_sha)
        self._assert_park_survives()

        restore_fix_report(self.gh, self.issue, self.repo.published)
        self._adjudicated(self.issue)
        self._assert_handed_back()

    def test_receipt_survives_report_settlement(self) -> None:
        self.issue = self._accepted(fix_report_required=True)
        restore_fix_report(self.gh, self.issue, self.repo.published)
        with (
            patch.object(self.gh, "set_workflow_label", side_effect=RuntimeError("interrupted handoff")),
            self.assertRaisesRegex(RuntimeError, "interrupted handoff"),
        ):
            self._adjudicated(self.issue)
        self.push.assert_called_once()
        self.push.reset_mock()
        self.pull_request.head.sha = self.repo.published
        self._settle_report_on_pr()
        self._adjudicated(self.issue)
        self._assert_handed_back()

    def _settle_report_on_pr(self) -> None:
        state = self.gh.read_pinned_state(self.issue)
        publication = report_binding.ReportPublication(
            pull_request=self.pull_request, repo_slug=self.repo.spec.slug,
            branch=self.branch, commit=self.repo.published,
        )
        report_binding.binds_and_publishes(self.gh, self.issue, state, publication)
        self.assertIsNotNone(report_settlement_state.read_current_report(state))

    def _assert_park_survives(self) -> None:
        comments = list(self.gh.posted_comments)
        self._adjudicated(self.issue)
        held = self.gh.pinned_data(self.issue.number)
        self.assertEqual(self.gh.workflow_label(self.issue), LABEL_DECOMPOSING)
        self.assertEqual(held.get("park_reason"), "late_fix_report_missing")
        self.assertEqual(held.get(KEY_APPROVED_SHA), self.repo.published)
        self.assertIsNone(held.get(KEY_PUBLISHED_SHA))
        self.assertEqual(self.gh.posted_comments, comments)

    def _assert_handed_back(self) -> None:
        settled = self.gh.pinned_data(self.issue.number)
        self.assertEqual(self.gh.workflow_label(self.issue), "workflow:fixing")
        self.assertEqual(settled[KEY_PUBLISHED_SHA], self.repo.published)
        self.assertIsNone(settled.get(KEY_APPROVED_SHA))
        self.assertFalse(settled.get("awaiting_human"))
        self.push.assert_not_called()


class UnconfirmedReceiptTest(_AcceptedCheckoutCase):
    """The handoff of an accepted fix waits for its publication receipt to be confirmed."""

    def test_an_unconfirmed_receipt_holds_the_handoff(self) -> None:
        # The push lands on the pull request but the receipt's write does not
        # confirm: the label stays on adjudication with the approval kept, and
        # the next tick records the receipt over the head the pull request
        # already carries, pushing nothing more, before it hands the fix back.
        issue = self._accepted(fix_report_required=True)
        published = self.repo.published
        restore_fix_report(self.gh, issue, published)
        self.push.side_effect = self._lands_on_the_pr
        refused = partial(self._refuses_the_receipt, self.gh.edit_pinned_state)
        with patch.object(self.gh, "edit_pinned_state", side_effect=refused):
            self._adjudicated(issue)
        held = self.gh.pinned_data(issue.number)
        self.assertEqual(
            (self.gh.workflow_label(issue), held.get(KEY_APPROVED_SHA), held.get(KEY_PUBLISHED_SHA)),
            (LABEL_DECOMPOSING, published, None),
        )
        self.push.reset_mock(side_effect=True)
        self._adjudicated(issue)
        settled = self.gh.pinned_data(issue.number)
        self.assertEqual(
            (self.gh.workflow_label(issue), settled.get(KEY_APPROVED_SHA), settled.get(KEY_PUBLISHED_SHA)),
            ("workflow:fixing", None, published),
        )
        self.push.assert_not_called()

    def _lands_on_the_pr(self, *_args, revision, **_kwargs) -> bool:
        push_questions._asks()
        self.pull_request.head.sha = revision
        return True

    def _refuses_the_receipt(self, edit, issue, state, **options):
        """The pinned comment does not confirm the write that records the publication receipt."""
        if state.get(KEY_PUBLISHED_SHA) == self.repo.published:
            return PinnedEdit.UNCONFIRMED
        return edit(issue, state, **options)


class AcceptedReportReadTest(ObservedCloseCase, _AcceptedCheckoutCase):
    """Only a successful report read on an open publication can release an accepted fix."""

    def test_close_during_the_final_push_checks(self) -> None:
        for checkout in (False, True):
            with self.subTest(checkout=checkout):
                self.setUp()
                if checkout:
                    self._assert_close_holds_push(evidence, "_checkout_identity")
                else:
                    self._assert_close_holds_push(self.gh, "read_pinned_state")

    def test_transient_read_keeps_the_approval(self) -> None:
        self.issue = self._accepted()
        restore_fix_report(self.gh, self.issue, self.repo.published)
        self.push.side_effect = self._unread_at_push
        self._adjudicated(self.issue)
        held = self.gh.pinned_data(self.issue.number)
        self.assertEqual(held[KEY_APPROVED_SHA], self.repo.published)
        self.assertIsNone(held.get("park_reason"))
        announced = any("developer report" in body for _, body in self.gh.posted_comments)
        self.assertFalse(announced)
        self.assertEqual(self.gh.workflow_label(self.issue), LABEL_DECOMPOSING)

    def test_withdrawal_during_approval(self) -> None:
        issue = self._accepted()
        restore_fix_report(self.gh, issue, self.repo.published)
        self._write = self.gh.write_pinned_state
        edit = self.gh.edit_pinned_state
        with (
            patch.object(self.gh, "write_pinned_state", side_effect=partial(self._withdraws_ahead_of, self._write)),
            patch.object(self.gh, "edit_pinned_state", side_effect=partial(self._withdraws_ahead_of, edit)),
        ):
            self._adjudicated(issue)
        held = self.gh.pinned_data(issue.number)
        self.assertTrue(held.get(UNREPORTED_WORK))
        self.assertIsNone(held.get(REPORT_DELIVERY))
        self.assertIsNone(held.get(KEY_APPROVED_SHA))
        self.assertEqual(held.get("late_result_verdict"), "single")
        self.push.assert_not_called()

    def _assert_close_holds_push(self, owner, reading: str) -> None:
        self._fresh_process()
        self.issue = self._accepted()
        restore_fix_report(self.gh, self.issue, self.repo.published)
        self.push.side_effect = partial(self._close_at_read, owner, reading)
        self._adjudicated(self.issue)
        self.push.assert_called_once()
        self.assertEqual(self.gh.workflow_label(self.issue), LABEL_DECOMPOSING)

    def _close_at_read(self, owner, reading: str, *_args, **_kwargs) -> None:
        close = partial(self._latch_close, self.repo.spec.slug, self.issue.number)
        read = _RacesPastTheStep(getattr(owner, reading), close)
        with patch.object(owner, reading, side_effect=read):
            push_questions._asks()
        self.fail("The accepted fix reached git push on a closed issue")

    def _unread_at_push(self, *_args, **_kwargs) -> None:
        with patch.object(self.gh, "read_pinned_state", side_effect=RuntimeError("pin unavailable")):
            push_questions._asks()
        self.fail("The accepted fix reached git push on an unreadable pin")

    def _withdraws_ahead_of(self, write, issue, state, **options):
        """An operator withdraws the report just before `write` takes the approval to the pinned comment."""
        if state.get(KEY_APPROVED_SHA):
            current = self.gh.read_pinned_state(issue)
            current.set(REPORT_DELIVERY, None)
            current.set(UNREPORTED_WORK, True)
            self._write(issue, current)
        return write(issue, state, **options)
