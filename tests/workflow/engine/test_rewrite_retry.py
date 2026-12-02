# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The retry of a replay an interrupted tick never published, through the per-tick refresh and the workflow's recovery.

The recovery classifies the checkout against the remote its fetch verified,
the gate rules on the candidate before anything is pushed, the git owner
publishes exactly that candidate under the anchor's lease -- or refuses what
moved since it was read -- and a landing is handed to the one finish every
landing gets. Each case reads back what GitHub was left with: PR #42's head,
the label, the pinned record, the notices and events, the pushes made, and
what the next tick does.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.git import push_questions
from orchestrator.github.pinned_state import PinnedEdit
from orchestrator.workflow.engine import base_refresh
from tests.git.base_sync.candidate_reads_support import _checkout_carries
from tests.workflow import interleaving
from tests.workflow.engine import (
    rewrite_gate_holds_support as holds,
    rewrite_publication_moves as moves,
    rewrite_publication_test_support as world,
    rewrite_retry_test_support as retry,
)
from tests.workflow.fixtures import LABEL_FIXING
from tests.workflow.report_values import _recovered_report

# What moves after the gate measured the replay and before the git owner reads
# it again for its push, and where PR #42 is left standing.
MOVES = (
    ("work landing on the checkout", moves.lands_on_the_checkout, retry.ANCHOR),
    ("a base ref repointed", moves.REWOUND, retry.ANCHOR),
    ("somebody's push to the branch", moves.PUSHED_OVER, world.FOREIGN),
    ("a remote that stops answering", moves.silences_the_remote, retry.ANCHOR),
)


def _fix_report_on(case: retry.RetryCase, source: str) -> None:
    """Park an interrupted fixing replay with a report written on the given commit."""
    case._fresh(
        label=LABEL_FIXING, pending_auto_base_rebase_rewrite_stage=LABEL_FIXING,
        awaiting_human=True, park_reason="report_undeliverable", last_action_comment_id=1,
    )
    issue = case.gh.get_issue(retry.ISSUE)
    state = case.gh.read_pinned_state(issue)
    state.state_data.update(_recovered_report(issue, route=LABEL_FIXING, source_sha=source))
    case.gh.write_pinned_state(issue, state)


class RetriedReplayTest(retry.RetryCase):
    """A replay the record names, over a remote still on the anchor, published once and finished once."""

    def test_the_replay_is_pushed_once_and_finished(self) -> None:
        self.retry_ticks_twice()

        self.assertEqual(self.world.pushes, [retry.RETRIED])
        self._assert_finished()

    def test_a_lost_answer_is_not_pushed_again(self) -> None:
        # The push reached the remote and git answered a failure: read again,
        # the remote stands on the replay, so the landing is finished as the
        # push this tick made rather than rolled back off a branch carrying it.
        self.world.answered = False

        self.retry_ticks_twice()

        self.assertEqual(self.world.pushes, [retry.RETRIED])
        self._assert_finished()

    def retry_ticks_twice(self) -> None:
        """The tick that retries, and the one after it, which has no anchor left to answer."""
        self._ticks()
        self._ticks()


class HeldFixReplayTest(retry.RetryCase):
    """An interrupted replay and a held fix both claim the same checkout."""

    def test_the_anchor_gets_one_actionable_notice(self) -> None:
        for parked, lag in ((True, 0), (False, 0), (True, None)):
            with self.subTest(parked=parked, lag=lag):
                self._fresh(
                    label=LABEL_FIXING, pending_auto_base_rebase_rewrite_stage=LABEL_FIXING,
                    developer_report_unreported_work=True, awaiting_human=parked,
                    park_reason="report_undeliverable" if parked else None,
                )
                with patch.object(base_refresh, "_worktree_behind_base", return_value=lag):
                    self._assert_one_notice()
        # HEAD reads as the reported replay, then behind the recovery's fetch
        # as the anchor or a commit of nobody's. Classified, either is a
        # rollback that resets the checkout under the work the report
        # describes; the anchor is kept instead, with the same notice.
        for fetched in (retry.ANCHOR, world.FOREIGN):
            with self.subTest(fetched=fetched):
                _fix_report_on(self, retry.REPLAY)
                self._assert_one_notice(fetched=fetched)

    def test_an_unconfirmed_park_recovers_its_notice(self) -> None:
        _fix_report_on(self, retry.ANCHOR)
        early_reply = self._replies()
        with patch.object(self.gh, "edit_pinned_state", return_value=PinnedEdit.UNCONFIRMED):
            self._ticks()
        self.assertEqual(retry.parked(self.gh), (True, "report_undeliverable"))
        notice_id = self.gh.get_issue(retry.ISSUE).comments[-1].id
        self._assert_one_notice()
        self.assertIn(notice_id, self.gh.pinned_data(retry.ISSUE)["orchestrator_comment_ids"])
        self.assertGreater(early_reply, retry.watermark(self.gh) or 0)

    def test_a_matching_report_releases_the_replay(self) -> None:
        # A HEAD that would not read for one poll says nothing about the
        # replay, whether it failed ahead of the recovery or in the snapshot
        # the recovery reads behind its fetch, and neither does a lag against
        # base that would not resolve, even where HEAD then reads as the
        # replay: that poll holds with the report, the anchor and the
        # checkout as they were -- nothing reset, abandoned, parked, written
        # or announced -- and the next publishes the replay all the same.
        for unread in ({}, {"standing": ""}, {"fetched": ""}, {"lag": False}):
            with self.subTest(unread=unread):
                _fix_report_on(self, retry.REPLAY)
                if unread:
                    kept = self.gh.pinned_data(retry.ISSUE)
                    self._ticks(**unread)
                    self.assertEqual(self.gh.pinned_data(retry.ISSUE), kept)
                    self.assertEqual((self.world.pushes, self.gh.posted_comments), ([], []))
                    self.assertFalse(self.git.ran(retry.RESET_ONTO_THE_ANCHOR))
                checked = interleaving._RacesTheStep(self.world.push, push_questions._asks)
                with patch.object(self.world, "push", checked):
                    self._ticks()
                self.assertEqual(self.world.pushes, [retry.RETRIED])
                self.assertEqual(retry.head(self.gh), retry.REPLAY)

    def test_withdrawal_stops_a_reported_replay(self) -> None:
        _fix_report_on(self, retry.REPLAY)
        attempt = retry.attempt(self.gh)
        withdrawal = interleaving._RacesTheStep(self.world.push, self._withdraw_before_push)
        with patch.object(self.world, "push", withdrawal):
            self._ticks()
        self.assertEqual(self.world.pushes, [])
        self.assertEqual(retry.head(self.gh), retry.ANCHOR)
        self.assertEqual(retry.attempt(self.gh), attempt)
        self.assertTrue(self.gh.pinned_data(retry.ISSUE)["developer_report_unreported_work"])

    def _withdraw_before_push(self) -> None:
        issue = self.gh.get_issue(retry.ISSUE)
        state = self.gh.read_pinned_state(issue)
        state.set("developer_report_delivery", None)
        state.set("developer_report_unreported_work", True)
        self.gh.write_pinned_state(issue, state)
        push_questions._asks()

    def _assert_one_notice(self, **ticks) -> None:
        attempt = retry.attempt(self.gh)

        self._ticks(**ticks)
        self._assert_reply_pending()

        self.assertEqual(retry.attempt(self.gh), attempt)
        self.assertEqual(self.world.pushes, [])
        self.assertEqual(retry.parked(self.gh), (True, "auto_base_rebase_failed"))
        self.assertEqual(len(self.gh.posted_comments), 1)
        notice = self.gh.posted_comments[0][1]
        self.assertIn("developer report", notice)
        self.assertIn("`pending_auto_base_rebase_*` fields on the pinned issue comment", notice)
        self.assertFalse(self.git.ran(retry.RESET_ONTO_THE_ANCHOR))

    def _assert_reply_pending(self) -> None:
        cursor = retry.watermark(self.gh)
        self.assertGreater(self._replies(), cursor or 0)
        self._ticks()
        self.assertEqual(retry.watermark(self.gh), cursor)


class AnchorReportRepairTest(retry.RetryCase):
    """The report can be restored while the repair notice is being posted."""

    def test_report_repair_during_the_notice(self) -> None:
        _fix_report_on(self, retry.ANCHOR)
        repair = interleaving._RacesPastTheStep(self.gh.comment, self._restore_report)
        with patch.object(self.gh, "comment", repair):
            self._ticks()
        self.assertFalse(self.gh.pinned_data(retry.ISSUE).get("developer_report_unreported_work"))
        self.assertEqual(self.world.pushes, [])
        self._replies()
        self._ticks()
        self.assertEqual(self.world.pushes, [retry.RETRIED])

    def _restore_report(self) -> None:
        issue = self.gh.get_issue(retry.ISSUE)
        state = self.gh.read_pinned_state(issue)
        state.state_data.update(_recovered_report(issue, route=LABEL_FIXING, source_sha=retry.REPLAY))
        self.gh.write_pinned_state(issue, state)


class RefusedRetryTest(retry.RetryCase):
    """A replay the git owner will not publish, and one the gate will not let through."""

    def test_what_moved_since_the_gate_is_refused(self) -> None:
        # Nothing is sent over a checkout, a base, or a remote that moved after
        # the measurement, nor over a remote nobody can read: the checkout goes
        # back onto its anchor and the issue parks for a human.
        for moved, move, left_on in MOVES:
            with self.subTest(moved):
                self._fresh()

                with world.races_the_reread(self, move):
                    self._ticks()

                self.assertEqual(self.world.pushes, [])
                self._assert_rolled_back(left_on)

    def test_a_dirty_checkout_is_reset_and_cleaned(self) -> None:
        # The leftovers would ride the push, so the checkout is put back onto
        # its anchor and cleaned before anything is measured or sent.
        _checkout_carries(self, "scratch.py")

        self._ticks()

        self.assertEqual(self.world.pushes, [])
        self._assert_rolled_back(retry.ANCHOR, retry.PARK_DIRTY)
        self.assertTrue(self.git.ran(retry.CLEAN))

    def test_only_an_adjudication_takes_the_attempt(self) -> None:
        # An ordinary replay is measured like any other push onto an open pull
        # request: past the ceiling, the gate hands the issue to an
        # adjudication with the replay standing and unreset, nothing is pushed,
        # announced, or routed to review, and the attempt goes to the live
        # generation with it. A count nobody can pin parks instead, so the
        # retried attempt stays pinned for the reply that brings it back.
        for count, relabelled, left, parked in holds.HOLDS:
            with self.subTest(count.__name__):
                self._fresh()

                with count():
                    self._ticks()

                self.assertEqual(self.world.pushes, [])
                self.assertEqual(self.gh.label_history, list(relabelled))
                self.assertEqual(holds.left_with(self.gh), left)
                self.assertEqual(retry.parked(self.gh), parked)
                self.assertFalse(self.git.ran(retry.RESET_ONTO_THE_ANCHOR))
                self.assertEqual(retry.said(self.gh), retry.SAID_NOTHING)

    def test_a_refused_reset_keeps_the_attempt(self) -> None:
        # The lease is rejected and the reset that would undo the replay is
        # refused, so the branch may still be standing on it: the anchor and
        # the record naming the replay are kept, and the issue parks.
        self._rejected_under_a_refused_reset()

        self.assertEqual(self.world.pushes, [retry.RETRIED])
        self.assertEqual(retry.head(self.gh), retry.ANCHOR)
        self.assertEqual(retry.parked(self.gh), (True, retry.PARK_PUSH_FAILED))
        attempt = retry.attempt(self.gh)
        self.assertEqual(attempt[retry.KEY_PENDING_PUSH], retry.ANCHOR)
        self.assertEqual(attempt[retry.KEY_REWRITE_SHA], retry.REPLAY)
        self.assertEqual(retry.said(self.gh), retry.SAID_NOTHING)

    def test_a_reply_retries_the_kept_attempt(self) -> None:
        # Nothing moves until a human replies. The reply brings the recovery
        # back, the same replay is pushed again under the same lease, and the
        # finish spends the reply along with the park it answered.
        self._rejected_under_a_refused_reset()
        self._ticks()
        self.assertEqual(self.world.pushes, [retry.RETRIED])

        self._repaired()
        reply = self._replies()
        self._ticks()

        self.assertEqual(self.world.pushes, [retry.RETRIED, retry.RETRIED])
        self._assert_finished()
        spent = (retry.parked(self.gh), retry.watermark(self.gh))
        self.assertEqual(spent, ((False, None), reply))

    def _rejected_under_a_refused_reset(self) -> None:
        """Run the retry against a lease the remote rejects, and a reset git refuses."""
        self.world.rejects = True
        self.git.refuses_reset = True
        self._ticks()

    def _repaired(self) -> None:
        """The remote takes the lease again, and git resets."""
        self.world.rejects = False
        self.git.refuses_reset = False


class HandedOverReplyTest(retry.RetryCase):
    """The reply that brought a parked attempt back, where the gate hands its replay to an adjudication."""

    def test_the_gate_spends_only_a_retry(self) -> None:
        # A reply that only asked for the retry is the attempt's, recorded read
        # in the gate's own write -- the one that takes its park down -- so no
        # crash leaves it waiting for the adjudication as guidance. A reply
        # that says more is left unread, for the adjudication to hand on.
        for body, spent in holds.REPLIES:
            with self.subTest(body):
                self._fresh(awaiting_human=True, park_reason=retry.PARK_PUSH_FAILED)
                holds.covers_the_thread(self.gh)
                reply = holds.replies(self, body)
                before = holds.read_through(self.gh)

                with holds.oversized():
                    self._ticks()

                read = (reply, holds.baseline_through(self.gh, reply)) if spent else before
                self.assertEqual(holds.left_with(self.gh), (None, None, retry.REPLAY))
                self.assertEqual(holds.read_through(self.gh), read)


if __name__ == "__main__":
    unittest.main()
