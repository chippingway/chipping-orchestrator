# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A reviewer-requested fix stays on its pull request until its developer report is ready.

Whole dispatched ticks over the fix loop's world (`fix_reports`): a reviewer
asks for changes, the developer resumed behind the label flip commits, and
what happens to that commit next is read back off the pull request, the label,
the pinned comment, and the runs each tick made. Two ways the report can go
missing are driven. A run that timed out after its commit, with the process
dying before its park was written, leaves only the handed request to say the
commit is the reviewer's fix. A report withdrawn from the pinned comment
before the push, with the approved commit then pushed by a maintainer, leaves
a commit the pull request already carries and no report of it.

Neither may reach a reviewer undescribed: no quiet poll, no relabel to
`workflow:validating` publishes the commit or spends the review round, and no
recovery runs a developer to find the work again. The reply that answers the
hold resumes the developer on the commit already there, and the round is
spent once, behind its report.
"""
from __future__ import annotations

import contextlib
import unittest
from functools import partial
from unittest.mock import MagicMock, patch

from orchestrator.git import push_questions
from orchestrator.workflow.engine import issue_processing as _issue_processing, report_delivery
from orchestrator.workflow.stages.validating import dev_fix as _dev_fix
from tests.workflow import drift_reports, fix_reports
from tests.workflow.fixtures import _TEST_SPEC, LABEL_FIXING, LABEL_VALIDATING, _agent

ISSUE = 1_794

PR_NUMBER = 17_940

PUBLISHED_HEAD = fix_reports.PUBLISHED_HEAD

FIXED_HEAD = fix_reports.FIXED_HEAD

UNDELIVERABLE = report_delivery.UNDELIVERABLE_REPORT

REVIEWER_ANCHOR = "pending_fix_reviewer_comment_id"
APPROVED_SHA = "late_approved_sha"
RETURNED_VERDICT = "review_returned_verdict"

# The checkout a quiet poll reads: the commit the run left, one ahead of the
# pull request, which has not moved.
STRANDED = drift_reports.STRANDED

# A head the pull request is moved to past the checkout, which neither carries.
MOVED_HEAD = "e" * len(PUBLISHED_HEAD)

# What a tick that published nothing and ran nobody did, over a pull request
# still on the head the round opened on.
NOTHING_DONE = (0, (), PUBLISHED_HEAD)

# The round still unspent, the issue parked for its report, and the commit
# recorded as undescribed work owing it.
HELD_FOR_THE_REPORT = (0, (True, UNDELIVERABLE), (True, True))

# The round spent once behind its report, nobody waiting, and nothing owed.
REPORTED_ROUND = (1, (False, None), (None, None))


class _ParkLost(RuntimeError):
    """The process dying where the timed-out round would have written its park."""


def _timed_out():
    """The developer's run, killed by its timeout after it committed."""
    return _agent(timed_out=True)


class _HeldFixWorld(fix_reports._FixReportMixin):
    """Whole ticks of the fix loop, dispatched on whatever label the issue carries."""

    def dispatched(self, *replies, **run_options) -> tuple:
        """One dispatched tick, answered by `replies` in order: the runs it made, what it pushed, and the PR head.

        Its push asks the final question every push asks before it lands, so
        whatever the gate would refuse at the last moment is refused here too,
        and only a push that landed counts as pushed.
        """
        runs = MagicMock(side_effect=fix_reports._Runs(*replies))
        pushed: list[str] = []
        run_options.setdefault("push_branch", partial(self._asks_then_lands, pushed))
        mocks = self._ticked(self._dispatch, runs, **run_options)
        return mocks["run_agent"].call_count, tuple(pushed), self.pull_request.head.sha

    def held(self) -> tuple:
        """The round, the park and its reason, and the debt the pinned comment records."""
        pinned = self.pinned()
        park = (pinned.get("awaiting_human"), pinned.get("park_reason"))
        debt = (pinned.get(report_delivery.UNREPORTED_WORK), pinned.get(report_delivery.OWED_REPORT))
        return pinned.get("review_round"), park, debt

    def reviewed(self, last_message: str = "read it"):
        """One dispatched tick over the stranded checkout, a reviewer standing by in case anything launches one."""
        reviewer = _agent(session_id=fix_reports.REVIEWER_SESSION, last_message=last_message)
        return self.dispatched(reviewer, **STRANDED)

    def _asks_then_lands(self, pushed: list[str], *_args, revision=None, **_kwargs) -> bool:
        """A push that asks its final question, then leaves the pull request on the commit it sent, in `pushed`."""
        push_questions._asks()
        if revision:
            self.pull_request.head.sha = revision
            pushed.append(revision)
        return True

    def _dispatch(self, github, issue, *, run_agent, **run_options):
        label = github.workflow_label(issue)
        route = partial(_issue_processing._route_issue_to_handler, github, _TEST_SPEC, issue, label)
        return self._run(route, run_agent=run_agent, **run_options)


class LostTimeoutParkTest(unittest.TestCase, _HeldFixWorld):
    """A committed fix whose timeout park was never written is held for its report."""

    def setUp(self) -> None:
        self.seeded(ISSUE, PR_NUMBER, LABEL_VALIDATING)
        lost = patch.object(_dev_fix, "_park_dev_fix_timeout", side_effect=_ParkLost)
        with lost, contextlib.suppress(_ParkLost):
            self.requested_fix(_timed_out())
        self.anchor = self.pinned()[REVIEWER_ANCHOR]

    def test_quiet_polls_hold_the_commit(self) -> None:
        # The first poll records the debt the commit owes before it retires
        # the handed request; the next announces the hold, once. Nobody runs,
        # nothing is pushed, the round stays unspent, and the reviewer's anchor
        # is kept for the round the report closes.
        self.assertTrue(self.pinned()[RETURNED_VERDICT])
        for _ in range(3):
            self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
        self.assertEqual(self.held(), HELD_FOR_THE_REPORT)
        pinned = self.pinned()
        self.assertEqual(pinned[REVIEWER_ANCHOR], self.anchor)
        self.assertFalse(pinned[RETURNED_VERDICT])
        notices = [body for _, body in self.github.posted_comments if report_delivery.HELD_FIX_NOTICE in body]
        self.assertEqual(len(notices), 1)

    def test_an_edited_issue_holds_the_commit(self) -> None:
        # The issue is edited before the first poll, so the subject the handed
        # request was about no longer stands: the request is retired over the
        # report debt its commit owes all the same, and the next poll holds
        # the commit, the round unspent.
        self.issue.body = "Updated requirement while the developer timeout was being recovered."
        self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
        self.assertFalse(self.pinned()[RETURNED_VERDICT])
        self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
        self.assertEqual(self.held(), HELD_FOR_THE_REPORT)

    def test_a_diverged_branch_keeps_the_debt(self) -> None:
        # The pull request moves past the checkout before the first poll, so
        # the branch has diverged from it with the commit the run left. The
        # request is retired over that commit's report debt all the same, and
        # once the pull request is put back the quiet polls hold the commit,
        # the round unspent.
        self.pull_request.head.sha = MOVED_HEAD
        diverged = {**STRANDED, drift_reports.FETCHED_TIP: MOVED_HEAD, drift_reports.AHEAD_BEHIND: (1, 1)}
        self.assertEqual(self.dispatched(**diverged), (0, (), MOVED_HEAD))
        self.assertFalse(self.pinned()[RETURNED_VERDICT])
        self.pull_request.head.sha = PUBLISHED_HEAD
        for _ in range(2):
            self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
        self.assertEqual(self.held(), HELD_FOR_THE_REPORT)

    def test_a_relabel_publishes_nothing(self) -> None:
        # Moved to `workflow:validating` before any poll on fixing, and again
        # after one: the reviewer's stage never runs a reviewer over the
        # commit, pushes it, or spends the round on it.
        for polled in (False, True):
            with self.subTest(polled=polled):
                self.setUp()
                if polled:
                    self.dispatched(**STRANDED)
                self.github.apply_foreign_label(self.issue, LABEL_VALIDATING)
                for _ in range(3):
                    self.assertEqual(self.reviewed(), NOTHING_DONE)
                self.assertEqual(self.held(), HELD_FOR_THE_REPORT)

    def test_a_relabelled_reply_verifies_its_report(self) -> None:
        # Held on `workflow:validating`, the reply resumes the developer, who
        # verifies a description that neither closes the issue nor names the
        # session. Its settlement would refuse it, so the push is refused
        # first on this label as on fixing: the commit stays local, the round
        # unspent, and the issue parked for a report.
        self.github.apply_foreign_label(self.issue, LABEL_VALIDATING)
        self.reviewed()
        self.pull_request.body = "Report on the fix, with no closing reference or session attribution."
        fix_reports.replied(self, "Please finish reporting the outstanding reviewer fix.")
        verified = fix_reports.verified(PR_NUMBER, None, self.pull_request.body)
        self.assertEqual(self.dispatched(verified, **STRANDED), (1, (), PUBLISHED_HEAD))
        round_and_park = self.held()[:2]
        self.assertEqual(round_and_park, (0, (True, UNDELIVERABLE)))

    def test_a_reply_resumes_on_the_commit(self) -> None:
        # The reply resumes the one developer on the commit already there; its
        # report goes out with that commit, which spends the round once and
        # hands the pull request back to its reviewer.
        self.dispatched(**STRANDED)
        fix_reports.replied(self, "Report on the fix in the worktree.")
        resumed = self.dispatched(fix_reports.reported(), **STRANDED)
        self.assertEqual(resumed, (1, (FIXED_HEAD,), FIXED_HEAD))
        self.assertEqual(self.held(), REPORTED_ROUND)
        self.assertEqual(self.github.label_history[-1], (ISSUE, LABEL_VALIDATING))
        self.assertEqual(len(self.published_reports()), 1)


class LandedTimeoutParkTest(unittest.TestCase, _HeldFixWorld):
    """A timeout park that landed holds its commit through a relabel too."""

    def test_a_relabel_publishes_nothing(self) -> None:
        self.seeded(ISSUE, PR_NUMBER, LABEL_VALIDATING)
        self.requested_fix(_timed_out())
        self.github.apply_foreign_label(self.issue, LABEL_VALIDATING)
        self.assertEqual(self.reviewed(), NOTHING_DONE)
        round_, _, debt = self.held()
        self.assertEqual((round_, debt[0]), (0, True))


class WithdrawnReportTest(unittest.TestCase, _HeldFixWorld):
    """A report withdrawn ahead of the push keeps the approved commit's round on its pull request.

    The size gate approved the fix and the push was asking its last question
    when the report was withdrawn, so the push never went out; a maintainer
    then pushed the approved commit by hand.
    """

    def setUp(self) -> None:
        self.seeded(ISSUE, PR_NUMBER, LABEL_VALIDATING)
        self.requested_fix(fix_reports.reported(), push_branch=self._withdraws_the_report)
        self.anchor = self.pinned()[REVIEWER_ANCHOR]
        self.assertEqual(self.pinned()[APPROVED_SHA], FIXED_HEAD)
        self.pull_request.head.sha = FIXED_HEAD

    def test_a_quiet_poll_keeps_the_round(self) -> None:
        # The commit is on the pull request and nothing describes it, so
        # fixing keeps the round, its anchor and the approval, and asks --
        # where only the approval still says a report is required, too.
        for approval_only in (False, True):
            with self.subTest(approval_only=approval_only):
                self._withdrawn(approval_only)
                for _ in range(2):
                    quiet = self.dispatched(**self._in_sync())
                    self.assertEqual(quiet, (0, (), FIXED_HEAD))
                round_and_park = self.held()[:2]
                self.assertEqual(round_and_park, (0, (True, UNDELIVERABLE)))
                pinned = self.pinned()
                self.assertEqual(pinned[REVIEWER_ANCHOR], self.anchor)
                self.assertEqual(pinned[APPROVED_SHA], FIXED_HEAD)
                self.assertEqual(self.github.label_history[-1], (ISSUE, LABEL_FIXING))

    def test_a_reply_settles_then_the_approval_lands(self) -> None:
        # The reply resumes the developer, whose report settles on the commit
        # the pull request carries: the round is spent there, and the
        # hand-back waits for the approval still owed to the pull request.
        # The next tick pays it against the head the pull request already
        # carries -- a push that moves nothing -- and hands the round back,
        # spending nothing more and running nobody. Only the settlement pays
        # it where the approval alone says a report is required.
        for approval_only in (False, True):
            with self.subTest(approval_only=approval_only):
                self._withdrawn(approval_only, polls=1)
                fix_reports.replied(self, "Write the report for the commit on the PR.")
                resumed = self.dispatched(fix_reports.reported(), **self._in_sync())
                self.assertEqual(resumed, (1, (), FIXED_HEAD))
                self.assertEqual(self.held(), REPORTED_ROUND)
                self.assertEqual(self.github.label_history[-1], (ISSUE, LABEL_FIXING))
                paid = self.dispatched(**self._in_sync())
                self.assertEqual(paid, (0, (FIXED_HEAD,), FIXED_HEAD))
                pinned = self.pinned()
                settled = (pinned["review_round"], pinned[APPROVED_SHA], pinned["implementing_published_sha"])
                self.assertEqual(settled, (1, None, FIXED_HEAD))
                self.assertEqual(self.github.label_history[-1], (ISSUE, LABEL_VALIDATING))
                self.assertEqual(len(self.published_reports()), 1)

    def _withdrawn(self, approval_only: bool, polls: int = 0) -> None:
        """The withdrawal afresh, then `polls` quiet polls.

        `approval_only` also clears both report-debt flags first, so only the
        approval says the commit needs its report.
        """
        self.setUp()
        if approval_only:
            state = self.github.read_pinned_state(self.issue)
            state.set(report_delivery.UNREPORTED_WORK, None)
            state.set(report_delivery.OWED_REPORT, None)
            self.github.write_pinned_state(self.issue, state)
            self.assertTrue(state.get("late_approved_fix_report"))
        for _ in range(polls):
            self.dispatched(**self._in_sync())

    def _in_sync(self) -> dict:
        """A checkout standing where the pull request does."""
        head = self.pull_request.head.sha
        return {drift_reports.HEAD_SHAS: (head, head), drift_reports.FETCHED_TIP: head, "branch_ahead_behind": (0, 0)}

    def _withdraws_the_report(self, *_args, **_kwargs) -> None:
        """An operator withdraws the report from the pinned comment as the push asks its last question."""
        state = self.github.read_pinned_state(self.issue)
        state.set("developer_report_delivery", None)
        state.set(report_delivery.UNREPORTED_WORK, True)
        self.github.write_pinned_state(self.issue, state)
        push_questions._asks()
        self.fail("the push went out without its report")
