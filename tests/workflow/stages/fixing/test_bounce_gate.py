# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the no-feedback bounce is allowed to put on its pull request.

The bounce publishes a commit nobody measured -- an earlier round committed it
and never pushed it -- so it goes through the same cumulative gate the shared
dev-fix publication does. Allowed, the push carries whatever the branch
accumulated in one go, named against the commit that was measured and pinned
to the head the proof was taken against. Held, the bounce does not happen at
all: relabelling over the adjudication the gate just opened would publish the
very question it asked.

The refusals close the same windows the other gated seams close. A pull
request somebody moved between the proof and the push, and one somebody closed
in that window, each leave the commit on the branch for a round that can vouch
for it -- and a bounce behind a push that already landed finds nothing ahead,
so it counts no second round.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator import config
from tests.workflow import fixtures
from tests.workflow.stages.fixing import (
    bounce_gate_support as support,
    fixing_test_support as fixing,
    published_gate_support as published_gate,
)

PARK_UNPROVED_BRANCH = "stranded_unproved"


class GatedBounceTest(unittest.TestCase, support._GatedBounceMixin):
    """A stranded commit measured against what its pull request comes to."""

    def test_what_the_branch_accumulated_is_measured(self) -> None:
        # No run stands behind this push, so nothing else has read what the
        # pull request would come to with the commit in it. The reading is
        # cumulative -- from the base the REMOTE names to the checkout's head
        # -- so a round killed several commits in meets the ceiling on their
        # total rather than on the last one's diff, and one push carries the
        # tip either way.
        for ahead in (support.ONE_COMMIT, support.SEVERAL_COMMITS):
            with self.subTest(ahead=ahead[0]):
                scenario = self._seed_gated_bounce()

                mocks = self._bounce(
                    scenario,
                    **{support.AHEAD_BEHIND: ahead, support.ADDED_LINES: support.UNDER_THE_CEILING},
                )

                mocks[fixing.RUN_AGENT].assert_not_called()
                mocks[support.COUNT_ADDED_LINES].assert_called_once()
                self.assertEqual(
                    mocks[support.COUNT_ADDED_LINES].call_args.args[1:],
                    (fixtures.MEASURED_BASE_SHA, fixtures.MEASURED_CANDIDATE_SHA),
                )
                pushed = self._assert_pushed_once(mocks)
                self.assertEqual(pushed.kwargs[support.REVISION], fixtures.MEASURED_CANDIDATE_SHA)
                self.assertEqual(pushed.kwargs[support.LEASE], fixtures.DEFAULT_PR_HEAD_SHA)
                self._assert_bounced(scenario, round_n=support.SPENT_ROUND)

    def test_a_landed_bounce_leaves_a_receipt(self) -> None:
        # The receipt names what this branch put on the remote and the head it
        # replaced. Without the pair, a later tick reading a pull request
        # rewound onto a commit published rounds ago would take it for this
        # push having landed.
        scenario = self._seed_gated_bounce()

        self._bounce(scenario, added_lines=support.UNDER_THE_CEILING)

        pinned = self._pinned(scenario)
        self.assertEqual(pinned[support.KEY_RECEIPT_SHA], fixtures.MEASURED_CANDIDATE_SHA)
        self.assertEqual(pinned[support.KEY_RECEIPT_LEASE], fixtures.DEFAULT_PR_HEAD_SHA)


class HeldBounceTest(unittest.TestCase, support._GatedBounceMixin):
    """What a stranded commit past the ceiling stops the bounce from doing."""

    def setUp(self) -> None:
        self.scenario = self._seed_gated_bounce()
        with patch.object(config, support.MAX_ADDED_LINES, support.CEILING):
            self.mocks = self._bounce(
                self.scenario,
                **{
                    support.AHEAD_BEHIND: support.SEVERAL_COMMITS,
                    support.ADDED_LINES: support.PAST_THE_CEILING,
                },
            )

    def test_the_bounce_does_not_happen(self) -> None:
        # The gate owns the issue from here, so the relabel this exit exists
        # to make belongs to a bounce that is not happening: moving the issue
        # back to `validating` would hand a reviewer the head the adjudication
        # is still deciding about.
        self._assert_held(self.scenario, self.mocks)
        self.assertEqual(
            self.scenario.github.label_history, [(fixing.ISSUE, fixtures.LABEL_DECOMPOSING)],
        )

    def test_the_hold_records_what_it_was_entered_on(self) -> None:
        # None of it is re-derivable once the adjudication label has replaced
        # the stage: the pair a settled verdict republishes from, and the
        # publication the reading was taken over.
        pinned = self._pinned(self.scenario)

        self.assertEqual(pinned[support.KEY_ADDITIONS], support.PAST_THE_CEILING)
        self.assertEqual(pinned[support.KEY_BASE_SHA], fixtures.MEASURED_BASE_SHA)
        self.assertEqual(pinned[support.KEY_CANDIDATE_SHA], fixtures.MEASURED_CANDIDATE_SHA)
        self.assertEqual(pinned[support.KEY_PUBLISHED_SHA], fixtures.DEFAULT_PR_HEAD_SHA)
        self.assertEqual(pinned[support.KEY_SOURCE_STAGE], fixtures.LABEL_FIXING)

    def test_the_hold_spends_round_and_bookmarks(self) -> None:
        # A held fix supersedes the head the reviewer rejected exactly as a
        # landed one does, and the batch this bounce read is consumed either
        # way. Both ride the gate's own write, ahead of the label it moves:
        # applied after it they would be lost to any crash in that window,
        # with no later tick going back for them.
        pinned = self._pinned(self.scenario)

        self.assertEqual(pinned[fixing.REVIEW_ROUND], support.SPENT_ROUND)
        self.assertIsNone(pinned[fixing.PENDING_FIX_REVIEWER_COMMENT_ID])


class RefusedBounceTest(unittest.TestCase, support._GatedBounceMixin):
    """The publications the bounce may not make, and what it leaves instead."""

    def test_a_moved_pull_request_refuses(self) -> None:
        # The stranded proof was taken against the head the pull request was
        # standing on, and somebody landed on it since. The two readings do
        # not describe the same publication, so nothing is measured, nothing
        # is pushed, and the bounce does not relabel over a commit the pull
        # request never received.
        scenario = self._seed_gated_bounce()
        scenario.github.get_pr(fixing.PR_NUMBER).head.sha = support.MOVED_HEAD

        mocks = self._bounce(scenario, added_lines=support.UNDER_THE_CEILING)

        mocks[support.COUNT_ADDED_LINES].assert_not_called()
        self._assert_held(scenario, mocks)
        pinned = self._pinned(scenario)
        self.assertTrue(pinned[fixtures.KEY_AWAITING_HUMAN])
        self.assertEqual(pinned[fixtures.KEY_PARK_REASON], support.PARK_MEASUREMENT_FAILED)
        self.assertEqual(pinned[fixing.REVIEW_ROUND], support.SEEDED_ROUND)

    def test_a_closed_pull_request_refuses(self) -> None:
        # A closed pull request has nowhere for the push to land, so a reading
        # against it would adjudicate a question nobody can act on. The
        # preflight drains one that is already closed, so this is the state
        # arriving while the tick probes -- and the answer is the same refusal.
        scenario = self._seed_gated_bounce()

        with patch.object(
            scenario.github, support.GET_PR,
            side_effect=support._ClosedUnderTheProbe(scenario.github, fixing.PR_NUMBER),
        ):
            mocks = self._bounce(scenario, added_lines=support.UNDER_THE_CEILING)

        mocks[support.COUNT_ADDED_LINES].assert_not_called()
        self._assert_held(scenario, mocks)
        # The preflight read an OPEN pull request, so nothing was drained to a
        # terminal: what refused is the gate, on its own reading.
        self.assertEqual(scenario.github.label_history, [])
        pinned = self._pinned(scenario)
        self.assertEqual(pinned[fixtures.KEY_PARK_REASON], support.PARK_MEASUREMENT_FAILED)
        self.assertEqual(pinned[fixing.REVIEW_ROUND], support.SEEDED_ROUND)

    def test_a_missed_push_leaves_the_retry_owed(self) -> None:
        # The reading allowed the candidate and the push did not land, so the
        # commit is still owed a publication and the round it would spend is
        # unspent. Both ride the record: the approval names the commit and the
        # head to pin it to, and the bookkeeping this route owed travels with
        # it, because the tick that finally lands it has no run of its own to
        # re-derive a round or a consumed batch from. The bounce itself still
        # lands -- the commit waits on the branch for a push that can vouch
        # for it.
        scenario = self._seed_gated_bounce()

        mocks = self._bounce(
            scenario, added_lines=support.UNDER_THE_CEILING, push_branch=False,
        )

        self._assert_pushed_once(mocks)
        pinned = self._pinned(scenario)
        self.assertEqual(pinned[support.KEY_APPROVED_SHA], fixtures.MEASURED_CANDIDATE_SHA)
        self.assertEqual(pinned[support.KEY_APPROVED_LEASE], fixtures.DEFAULT_PR_HEAD_SHA)
        self.assertIn([fixing.REVIEW_ROUND, support.SPENT_ROUND], pinned[support.KEY_SPENDS])
        self._assert_bounced(scenario, round_n=support.SEEDED_ROUND)

    def test_a_bounce_behind_a_push_counts_once(self) -> None:
        # The tick that published the stranded commit died before its relabel,
        # so this one reaches the same exit over a branch that is level with
        # its publication. There is nothing left to vouch for, so nothing is
        # measured or pushed and the round that push already spent is not
        # spent again -- the bounce itself still lands.
        scenario = self._seed_gated_bounce(**{
            fixing.REVIEW_ROUND: support.SPENT_ROUND,
            **published_gate.receipt_group(
                fixtures.MEASURED_CANDIDATE_SHA,
                lease=fixtures.DEFAULT_PR_HEAD_SHA,
                pull_request=fixing.PR_NUMBER,
            ),
        })
        scenario.github.get_pr(fixing.PR_NUMBER).head.sha = fixtures.MEASURED_CANDIDATE_SHA

        mocks = self._bounce(
            scenario,
            **{
                support.AHEAD_BEHIND: support.NOTHING_AHEAD,
                # "Level with its publication" is one commit named three
                # times: the remote the landed push left, the head the
                # checkout is standing on, and the pull request's own.
                support.FETCHED_TIP: fixtures.MEASURED_CANDIDATE_SHA,
                support.HEAD_SHAS: (fixtures.MEASURED_CANDIDATE_SHA,),
                support.ADDED_LINES: support.UNDER_THE_CEILING,
            },
        )

        mocks[support.COUNT_ADDED_LINES].assert_not_called()
        mocks[fixing.PUSH_BRANCH].assert_not_called()
        self._assert_bounced(scenario, round_n=support.SPENT_ROUND)


class CheckoutRaceRefusalTest(unittest.TestCase, support._GatedBounceMixin):
    """The two windows a checkout can move in, and the refusal each earns.

    No developer runs on this exit, so nothing in the worktree is this route's
    output: a head that moved under it is somebody else's commit -- another
    tick, an operator, a stray descendant -- and publishing it would send the
    reviewer work nothing on this tick ever read.
    """

    def test_a_checkout_moved_mid_reading_refuses(self) -> None:
        # The checkout moves WHILE the branch is being placed: the commit is
        # frozen, the count is taken against that id, and the re-proof finds
        # the worktree somewhere else. The count is still sound -- it named an
        # immutable commit -- but the push it would license would go out over
        # a checkout nothing here has read, so the reading refuses and the
        # bounce never reaches the gate at all.
        scenario = self._seed_gated_bounce()

        mocks = self._bounce(
            scenario,
            **{
                support.ADDED_LINES: support.UNDER_THE_CEILING,
                # Frozen before the count, and something else by the time the
                # re-proof reads it -- with the gate agreeing about where the
                # checkout ended up, so nothing downstream would catch it:
                # unfrozen, this tick measures and pushes the later commit.
                support.HEAD_SHAS: (fixtures.MEASURED_CANDIDATE_SHA, support.MOVED_HEAD),
                support.CANDIDATE_COMMIT: published_gate.FrozenCommit(sha=support.MOVED_HEAD),
            },
        )

        mocks[support.COUNT_ADDED_LINES].assert_not_called()
        self._assert_refused_without_a_reading(scenario, mocks)

    def test_a_checkout_that_moved_refuses(self) -> None:
        # The other end of the same race: the reading placed the branch and
        # the checkout moved before the gate proved it. No developer ran on
        # this tick, so nothing in the worktree is this route's output and a
        # head that moved under it is a different commit entirely -- another
        # tick, an operator, a stray descendant. The reading counted one
        # commit and the gate proves the checkout to another, so the two do
        # not describe the same candidate.
        scenario = self._seed_gated_bounce()

        mocks = self._bounce(
            scenario,
            **{
                support.ADDED_LINES: support.UNDER_THE_CEILING,
                # What the branch-placement probe counted, and what the gate
                # finds the checkout standing on a moment later.
                support.HEAD_SHAS: (fixtures.MEASURED_CANDIDATE_SHA,),
                support.CANDIDATE_COMMIT: published_gate.FrozenCommit(sha=support.MOVED_HEAD),
            },
        )

        mocks[support.COUNT_ADDED_LINES].assert_not_called()
        self._assert_held(scenario, mocks)
        pinned = self._pinned(scenario)
        self.assertTrue(pinned[fixtures.KEY_AWAITING_HUMAN])
        self.assertEqual(pinned[fixtures.KEY_PARK_REASON], support.PARK_MEASUREMENT_FAILED)
        self._assert_nothing_spent(pinned)

    def _assert_refused_without_a_reading(self, scenario, mocks) -> None:
        """The bounce that never reached the gate: held under its own park."""
        self._assert_held(scenario, mocks)
        pinned = self._pinned(scenario)
        self.assertTrue(pinned[fixtures.KEY_AWAITING_HUMAN])
        self.assertEqual(pinned[fixtures.KEY_PARK_REASON], PARK_UNPROVED_BRANCH)
        self._assert_nothing_spent(pinned)

    def _assert_nothing_spent(self, pinned) -> None:
        """No round counted and the bookmark left for a round that can vouch."""
        self.assertEqual(pinned[fixing.REVIEW_ROUND], support.SEEDED_ROUND)
        self.assertEqual(
            pinned[fixing.PENDING_FIX_REVIEWER_COMMENT_ID], fixing.REVIEWER_FEEDBACK_ID,
        )
