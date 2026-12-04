# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A reviewer-requested fix whose timeout park was lost is held for the report its commit owes.

Whole ticks routed by the issue's label (`issue_processing.
_route_issue_to_handler`) over the fix loop's world (`fix_reports`): a
reviewer asks for changes, the developer resumed behind the label flip
commits and is killed by its timeout, and the process dies before the
timeout's park is written. The handed change request is then the only record
that the commit on the branch is the reviewer's fix, and the recovery that
retires it (`validating/review_resume.py`) records the report that commit owes
in the very write that retires it -- on `workflow:fixing`, on
`workflow:validating` after a relabel, and over an issue edited meanwhile --
so no poll pushes the commit, runs an agent, or spends the review round, until
a reply resumes the developer on the commit already there.
"""
from __future__ import annotations

import contextlib
import unittest
from functools import partial
from unittest.mock import MagicMock, patch

from orchestrator.git import push_questions
from orchestrator.workflow.engine import (
    comments as _comments,
    issue_processing as _issue_processing,
    pickup as _pickup,
    report_delivery,
)
from orchestrator.workflow.stages.validating import dev_fix as _dev_fix, stranded as _stranded
from tests.workflow import drift_reports, fix_reports
from tests.workflow.fixtures import _TEST_SPEC, LABEL_VALIDATING, _agent

ISSUE = 1_794

PR_NUMBER = 17_940

PUBLISHED_HEAD = fix_reports.PUBLISHED_HEAD

FIXED_HEAD = fix_reports.FIXED_HEAD

UNDELIVERABLE = report_delivery.UNDELIVERABLE_REPORT

REVIEWER_ANCHOR = "pending_fix_reviewer_comment_id"

# The developer session the pinned comment says the round's developer ran in.
DEV_SESSION_ID = "dev_session_id"

# The debt the pinned comment records of work no report describes: the work
# itself, and the report it owes.
DEBT = (report_delivery.UNREPORTED_WORK, report_delivery.OWED_REPORT)

RETURNED_VERDICT = "review_returned_verdict"

AGENT_RUNS_USED = "agent_runs_used"

# The checkout every poll reads: the commit the timed-out run left, one ahead
# of the pull request, which has not moved.
STRANDED = drift_reports.STRANDED

# What a poll that published nothing and ran nobody did, over a pull request
# still on the head the round opened on.
NOTHING_DONE = (0, (), PUBLISHED_HEAD)

# How often the first poll reads the pinned comment: the dispatch's and the
# handler's readings, the subject's, and the park's preparation and commit --
# as often as the drop it records the debt in.
PINNED_READS = 5

# Each first poll the quiet polls start with: whether GitHub loses the
# response to the debt write, and whether a pickup anchored the thread's
# watermark (`last_action_comment_id`) for the park's bounded walk.
QUIET_POLLS = ((False, False), (True, False), (False, True))

# The fetch of the pull request's branch, landing.
FETCHED = MagicMock(returncode=0, stdout="", stderr="")

# The round still unspent, the issue parked for its report, and the commit
# recorded as undescribed work owing it.
HELD_FOR_THE_REPORT = (0, (True, UNDELIVERABLE), (True, True))

# The round spent once behind its report, nobody waiting, and nothing owed.
REPORTED_ROUND = (1, (False, None), (None, None))

# No park and no debt ever recorded, as `held` reads them behind the round.
NOTHING_HELD = ((None, None), (None, None))

# The branch readings that did not return (`stranded._StrandedEvidence.unread`).
UNREAD_BRANCHES = fix_reports.UNPROVED_HEADS[:-1]

# What moves the issue under the handed request: a relabel to
# `workflow:validating`, or an edit of its body, which moves the subject the
# request was about.
RELABELLED = "relabelled"

EDITED = "edited"

# Each move, and whether a poll on `workflow:fixing` ran ahead of it.
MOVES = ((RELABELLED, False), (RELABELLED, True), (EDITED, False))


class _ParkLost(RuntimeError):
    """The process dying where the timed-out round would have written its park."""


def _picks_up(case) -> int:
    """The thread's watermark anchored on a pickup comment, as a pickup records it; that watermark.

    The comment is not one the polls behind the lost park posted, so the
    count of their notices starts behind it.
    """
    github, issue = case.github, case.issue
    state = github.read_pinned_state(issue)
    _pickup._record_pickup_comment(state, _comments._post_issue_comment(github, issue, state, "Picked up."))
    github.write_pinned_state(issue, state)
    case.posted = len(github.posted_comments)
    return state.get("last_action_comment_id")


def _charges_a_run(case) -> None:
    """Another road charging a run of its own on `case`'s issue, which moves the run ledger."""
    state = case.github.read_pinned_state(case.issue)
    state.set(AGENT_RUNS_USED, state.get(AGENT_RUNS_USED, 0) + 1)
    case.github.write_pinned_state(case.issue, state)


def _refuses_the_edit(case) -> None:
    """GitHub refusing every edit of `case`'s pinned comment before it applies it, so none lands."""
    case.github.pinned_failures.refused.add(case.issue.number)


def _while_fetching(case, road, *_asked, **_named):
    """The pull request's branch fetched, during which `road` acts on `case`."""
    road(case)
    return FETCHED


class _HeldFixWorld(fix_reports._FixReportMixin):
    """Whole ticks of the fix loop, routed by whatever label the issue carries."""

    def dispatched(self, *replies, **run_options) -> tuple:
        """One routed tick, answered by `replies` in order: the runs it made, what it pushed, and the PR head.

        Its push asks the final question every push asks before it lands, so
        whatever the gate would refuse at the last moment is refused here too,
        and only a push that landed counts as pushed. How many times the tick
        read where the branch stands is kept on `readings`, and the runner it
        called on `runner`.
        """
        runs = MagicMock(side_effect=fix_reports._Runs(*replies))
        self.runner = runs
        pushed: list[str] = []
        run_options.setdefault("push_branch", partial(self._asks_then_lands, pushed))
        reads = patch.object(_stranded, "_stranded_evidence", wraps=_stranded._stranded_evidence)
        with reads as reading:
            mocks = self._ticked(self._dispatch, runs, **run_options)
            self.readings.append(reading.call_count)
        return mocks["run_agent"].call_count, tuple(pushed), self.pull_request.head.sha

    def held(self) -> tuple:
        """The round, the park and its reason, and the debt the pinned comment records."""
        pinned = self.pinned()
        park = (pinned.get("awaiting_human"), pinned.get("park_reason"))
        return pinned.get("review_round"), park, tuple(map(pinned.get, DEBT))

    def reviewed(self, **run_options):
        """One routed tick over the stranded checkout, a reviewer standing by in case anything launches one."""
        reviewer = _agent(session_id=fix_reports.REVIEWER_SESSION, last_message="read it")
        return self.dispatched(reviewer, **{**STRANDED, **run_options})

    def notices(self) -> int:
        """How many comments the polls behind the lost park posted on the issue."""
        return len(self.github.posted_comments) - self.posted

    def moved(self, how: str | None) -> None:
        """The issue relabelled to `workflow:validating`, or its body edited, as `how` names; None moves nothing."""
        if how == RELABELLED:
            self.github.apply_foreign_label(self.issue, LABEL_VALIDATING)
        elif how == EDITED:
            self.issue.body = "Updated requirement while the developer timeout was being recovered."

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
            # The developer's run, killed by its timeout after it committed.
            self.requested_fix(_agent(timed_out=True))
        self.anchor = self.pinned()[REVIEWER_ANCHOR]
        self.posted = len(self.github.posted_comments)
        self.readings: list[int] = []

    def test_quiet_polls_hold_the_commit(self) -> None:
        # The first poll records the debt the commit owes in the write that
        # retires the handed request, and announces the hold once -- that
        # write's response coming back, or GitHub applying it and losing its
        # response, which leaves the debt, the park, and the retirement landed
        # together. It reads the pinned comment five times and the issue
        # thread once to resolve the subject, and once more where a pickup
        # anchored the thread's watermark: the park's bounded walk behind its
        # notice, starting there. Nobody runs, nothing is pushed, the round
        # stays unspent, the reviewer's anchor is kept for the round the
        # report closes, and the two polls behind post nothing more.
        for lost, picked_up in QUIET_POLLS:
            with self.subTest(lost=lost, picked_up=picked_up):
                self.setUp()
                self.assertTrue(self.pinned()[RETURNED_VERDICT])
                walked = [None, _picks_up(self)] if picked_up else [None]
                if lost:
                    self.github.pinned_failures.lost.add(ISSUE)
                with (
                    patch.object(self.github, "read_pinned_state", wraps=self.github.read_pinned_state) as pins,
                    patch.object(self.github, "comments_after", wraps=self.github.comments_after) as thread,
                ):
                    self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
                    self.assertEqual(
                        (pins.call_count, [asked.args[1] for asked in thread.call_args_list]),
                        (PINNED_READS, walked),
                    )
                self.github.pinned_failures.lost.discard(ISSUE)
                self._assert_held()
                for _ in range(2):
                    self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
                self._assert_held()

    def test_a_moved_issue_holds_the_commit(self) -> None:
        # Relabelled to `workflow:validating` before the first poll or after
        # it, the reviewer's stage runs no reviewer, pushes nothing, and
        # spends no round over the commit. Edited before the first poll, the
        # subject the handed request was about no longer stands, and the
        # request is retired over the report its commit owes all the same.
        for how, polled in MOVES:
            with self.subTest(how=how, polled=polled):
                self.setUp()
                if polled:
                    self.assertEqual(self.dispatched(**STRANDED), NOTHING_DONE)
                self.moved(how)
                for _ in range(3):
                    self.assertEqual(self.reviewed(), NOTHING_DONE)
                self._assert_held()

    def test_a_reply_resumes_on_the_commit(self) -> None:
        # The reply answers the park the first poll left, resuming the one
        # developer in the session pinned before it, on the commit already
        # there; its report goes out with that commit, clearing the debt and
        # the park, and the round is spent once as the pull request goes back
        # to its reviewer.
        self.dispatched(**STRANDED)
        self.assertEqual(self.held(), HELD_FOR_THE_REPORT)
        pinned = self.pinned()[DEV_SESSION_ID]
        fix_reports.replied(self, "Report on the fix in the worktree.")
        resumed = self.dispatched(fix_reports.reported(), **STRANDED)
        self.assertEqual(resumed, (1, (FIXED_HEAD,), FIXED_HEAD))
        options = self.runner.call_args.kwargs["options"]
        self.assertEqual((pinned, options.resume_session_id), (fix_reports.DEV_SESSION, pinned))
        self.assertEqual(self.held(), REPORTED_ROUND)
        self.assertEqual(self.github.label_history[-1], (ISSUE, LABEL_VALIDATING))
        self.assertEqual(len(self.published_reports()), 1)

    def test_an_unread_branch_retires_nothing(self) -> None:
        # A branch reading that did not return, at each drop: the request
        # handed on `workflow:fixing`, the one waiting on `workflow:validating`,
        # and the one whose subject an edit moved. The tick writes the pinned
        # comment no time at all, posts and runs nothing, and the request
        # stays handed.
        for how in (None, RELABELLED, EDITED):
            for reading, unread in UNREAD_BRANCHES:
                with self.subTest(moved=how, reading=reading):
                    self.setUp()
                    self.moved(how)
                    before = (self.pinned(), self.github.write_state_calls)
                    self.assertEqual(self.reviewed(**unread), NOTHING_DONE)
                    self.assertEqual((self.pinned(), self.github.write_state_calls), before)
                    self.assertEqual(self.notices(), 0)

    def test_an_unlanded_debt_write_retires_nothing(self) -> None:
        # The write recording the debt and retiring the request does not
        # land: another road charges a run while the branch is read, moving
        # the run ledger the write was decided on as the poll read it, so its
        # preparation refuses it ahead of the notice; or GitHub refuses the
        # edit before applying it, behind the notice, so it does not land.
        # The request stays on the comment, and no debt or park is recorded.
        for road, notices in ((_charges_a_run, 0), (_refuses_the_edit, 1)):
            with self.subTest(road=road.__name__):
                self.setUp()
                handed = self.pinned()[RETURNED_VERDICT]
                fetch = partial(_while_fetching, self, road)
                self.assertEqual(self.dispatched(**STRANDED, authed_fetch_result=fetch), NOTHING_DONE)
                self.assertEqual(self.notices(), notices)
                self.assertEqual(self.pinned()[RETURNED_VERDICT], handed)
                self.assertEqual(self.held()[1:], NOTHING_HELD)

    def _assert_held(self) -> None:
        """The comment the quiet polls left: the debt and its park, the request retired, the anchor kept."""
        pinned = self.pinned()
        self.assertEqual(self.held(), HELD_FOR_THE_REPORT)
        self.assertIsNone(pinned[RETURNED_VERDICT])
        self.assertEqual(pinned[REVIEWER_ANCHOR], self.anchor)
        self.assertEqual(self.notices(), 1)
        self.assertEqual(max(self.readings), 1, self.readings)


if __name__ == "__main__":
    unittest.main()
