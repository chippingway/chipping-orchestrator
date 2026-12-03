# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A fix's size-gate approval, still owed its push when the next dispatch comes.

The gate approves a fix ahead of its push, so a push the final check refused --
its report withdrawn, or edited since it was verified -- leaves an approval the
reconciliation ahead of the next handler pays. It pays it only through the
fix-report decision every fix publication asks -- on `workflow:fixing`, and
under any label while the pin records the fix's own obligation -- and a fix
held for its report is handed to the fixing stage, whose reply resumes the
developer for a fresh report, or, off that stage, stops the tick under the
report park. A paid approval retires the report flag it carried.
"""
from __future__ import annotations

import unittest
from functools import partial
from unittest.mock import patch

from orchestrator.git import push_questions
from orchestrator.workflow.engine import issue_processing, report_delivery, report_delivery_state
from orchestrator.workflow.stages.implementing import late_fix_report
from tests.workflow import drift_reports, fix_reports
from tests.workflow.fixtures import _TEST_SPEC, LABEL_FIXING, LABEL_VALIDATING, _agent

ISSUE = 1_794
PR = 17_940
APPROVED = "late_approved_sha"
APPROVED_FIX_REPORT = "late_approved_fix_report"
PARK_REASON = "park_reason"

# The report a human posted on the pull request, which the resumed round verifies.
VERIFIED_REPORT = "### Report\n\nEvery case the reviewer named is covered; the suite passes."


class ApprovedFixReportTest(unittest.TestCase, fix_reports._FixReportMixin):
    """The approval the gate wrote for a fix whose push its final check refused."""

    def setUp(self) -> None:
        self.seeded(ISSUE, PR, LABEL_VALIDATING)
        self.requested_fix("Which cases should the report explain?")
        fix_reports.replied(self)

    def test_a_withdrawn_report_keeps_the_fix_local(self) -> None:
        # The report was withdrawn as the push was prepared. The next dispatch
        # owes the approval its push and asks the fix decision first: the work
        # is unreported, so the pull request stays where it was.
        self.parked_resume(fix_reports.reported(), **drift_reports.STRANDED, push_branch=self._withdraws_at_the_push)
        self.assertTrue(self.pinned()[APPROVED])
        self._dispatched(run_agent=_agent())
        self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)

    def test_a_relabelled_fix_keeps_its_report(self) -> None:
        # The same unreported fix, its park cleared and the issue relabelled
        # to `workflow:validating`. The pin's record of the unreported work
        # holds the push under any label, and no stage off `workflow:fixing`
        # can supply the report: the pull request and the round stay where
        # they were, no reviewer runs over a head the fix never reached, and
        # the tick parks once, asking for `workflow:fixing` back.
        self.parked_resume(fix_reports.reported(), **drift_reports.STRANDED, push_branch=self._withdraws_at_the_push)
        _relabels_unparked(self, LABEL_VALIDATING)
        said = len(self.github.posted_comments)
        mocks = self._dispatched(run_agent=_agent())
        mocks["run_agent"].assert_not_called()
        self.assertEqual(self.pull_request.head.sha, fix_reports.PUBLISHED_HEAD)
        pinned = self.pinned()
        self.assertEqual(pinned["review_round"], 0)
        self.assertEqual(pinned[PARK_REASON], report_delivery.UNDELIVERABLE_REPORT)
        notices = self.github.posted_comments[said:]
        self.assertEqual(len(notices), 1)
        self.assertIn(f"`{LABEL_FIXING}` back", notices[0][1])

    def test_a_refused_report_hands_the_reply_on(self) -> None:
        # The final check refused a report edited since it was verified, and
        # the live fix parked for it. A reply asking for a fresh report reaches
        # the fixing stage past the approval still owed -- held for the report
        # rather than stopping the tick -- and the developer resumes on it.
        report = fix_reports.published_report(self, VERIFIED_REPORT)
        self.parked_resume(
            fix_reports.verified(PR, report.id, report.body), **drift_reports.STRANDED,
            push_branch=partial(_edits_at_the_push, report),
        )
        self.assertEqual(self.pinned()["park_reason"], report_delivery.UNDELIVERABLE_REPORT)
        fix_reports.replied(self, "Please post a fresh report for the fix.")
        mocks = self._dispatched(
            run_agent=_agent(session_id=fix_reports.DEV_SESSION, last_message=fix_reports.reported()),
        )
        self.assertTrue(mocks["run_agent"].called)

    def test_a_paid_approval_retires_its_report_flag(self) -> None:
        # The approval carries the fix's report requirement
        # (`late_approved_fix_report`, seeded directly ahead of its writer),
        # and the report stands again as verified. The push that pays the
        # approval retires the flag with it, so the paid fix owes no report.
        report = fix_reports.published_report(self, VERIFIED_REPORT)
        self.parked_resume(
            fix_reports.verified(PR, report.id, report.body), **drift_reports.STRANDED,
            push_branch=partial(_edits_at_the_push, report),
        )
        report.body = VERIFIED_REPORT
        state = self.github.read_pinned_state(self.issue)
        approved = state.get(APPROVED)
        state.set(APPROVED_FIX_REPORT, True)
        self.github.write_pinned_state(self.issue, state)
        self._dispatched(run_agent=_agent())
        state = self.github.read_pinned_state(self.issue)
        self.assertEqual(self.pull_request.head.sha, approved)
        self.assertIsNone(state.get(APPROVED))
        self.assertIsNone(state.get(APPROVED_FIX_REPORT))
        self.assertFalse(late_fix_report.needs_report(state))

    def _dispatched(self, **run_options):
        """The next dispatch, its push landing: the reconciliation ahead of the handler, then the label's handler."""
        approved = self.pinned()[APPROVED]
        run_options.setdefault("push_branch", partial(_lands, self))
        route = partial(
            issue_processing._route_issue_to_handler,
            self.github, _TEST_SPEC, self.issue, self.github.workflow_label(self.issue),
        )
        with self._author_policy(), patch(drift_reports._WORKTREE_PATH, return_value=drift_reports._EXISTING_WORKTREE):
            return self._run(route, head_shas=(approved,), fetched_branch_tip=fix_reports.PUBLISHED_HEAD, **run_options)

    def _withdraws_at_the_push(self, *_args, **_kwargs) -> bool:
        """An operator withdraws the report as the push is prepared, and the final check refuses it."""
        state = self.github._pinned[self.issue.number]
        report_delivery_state.clear_delivered_report(state)
        state.set(report_delivery.UNREPORTED_WORK, True)
        push_questions._asks()
        return self.fail("The push went out past a withdrawn report")



def _lands(case, *args, **kwargs) -> bool:
    """The push, past the transport's final check."""
    push_questions._asks()
    return drift_reports._LandingPush(case.pull_request)(*args, **kwargs)


def _relabels_unparked(case, label: str) -> None:
    """An operator clears the issue's park and moves it to `label`."""
    state = case.github.read_pinned_state(case.issue)
    state.state_data.update(awaiting_human=False, park_reason=None)
    case.github.write_pinned_state(case.issue, state)
    case.github.apply_foreign_label(case.issue, label)


def _edits_at_the_push(report, *_args, **_kwargs) -> None:
    """A human edits the verified report as the push is prepared, and the final check refuses it."""
    report.body = f"{report.body}\n\nEdited after measurement."
    push_questions._asks()


if __name__ == "__main__":
    unittest.main()
