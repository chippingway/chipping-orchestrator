# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing drift behavior."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from orchestrator import config
from orchestrator.git.worktrees import (
    evidence as _evidence,
    models as _worktree_models,
    naming as _naming,
    paths as _worktree_paths,
)
from orchestrator.workflow.stages.fixing import handler as _fixing
from tests.support import fakes
from tests.workflow import fixtures, git_owners
from tests.workflow.stages.fixing import (
    fixing_drift_test_support as drift_support,
    fixing_routing_test_support as support,
    fixing_test_support as fixing_support,
)

# The base probe the reroute routes on, and the counter it seeds when it does.
COMMIT_COUNT = "_commit_count"
ON_BASE = 0
CONFLICT_ROUND = "conflict_round"

# A fetch that did not return, which is one of the readings that leaves a
# branch unplaced against its pull request.
REFUSED_FETCH = MagicMock(returncode=1, stderr="boom")


class FixingWorktreeDriftRoutingTest(
    drift_support._FixingWorktreeDriftFixtureMixin,
    unittest.TestCase,
):
    def test_stuck_push_failed_behind_base_routes(self) -> None:
        # Variant 1: stuck `push_failed` + worktree behind base ->
        # resolving_conflict rebases.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.BEHIND_BASE_ISSUE)
        with self._drift_patches(2):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.BEHIND_BASE_ISSUE))
        self._assert_routed(gh, support.BEHIND_BASE_ISSUE)
        self.recover.assert_called_once()

    def test_stuck_push_failed_unpushed_rebase_routes(self) -> None:
        # Variant 2: stuck `push_failed` + worktree ON base but local HEAD
        # differs from the stale remote PR head -> resolving_conflict
        # recognises the already-rebased worktree and republishes it.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.UNPUSHED_REBASE_ISSUE)
        with self._drift_patches(0, local_head="079210cabc"):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.UNPUSHED_REBASE_ISSUE))
        self._assert_routed(gh, support.UNPUSHED_REBASE_ISSUE)

    def test_stuck_push_failed_in_sync_stays_parked(self) -> None:
        # On base AND local HEAD == PR head: drift is not the underlying
        # blocker. The recovery already declared "stuck" -> bail silently
        # so the human can investigate, do not re-post any comment.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.IN_SYNC_ISSUE)
        with self._drift_patches(0, local_head=support.DRIFT_PR_HEAD):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.IN_SYNC_ISSUE))

        self.assertNotIn((support.IN_SYNC_ISSUE, fixtures.LABEL_RESOLVING_CONFLICT), gh.label_history)
        self.assertTrue(gh.pinned_data(support.IN_SYNC_ISSUE).get(fixtures.KEY_AWAITING_HUMAN))
        self.post.assert_not_called()

    def test_stuck_push_failed_dirty_stays_parked(self) -> None:
        # A dirty worktree is a park an operator may be inspecting;
        # `resolving_conflict` would reset it to the remote, so leave it.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.DIRTY_WORKTREE_ISSUE)
        with self._drift_patches(5, dirty=("src/x.py",)):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.DIRTY_WORKTREE_ISSUE))

        self.assertNotIn((support.DIRTY_WORKTREE_ISSUE, fixtures.LABEL_RESOLVING_CONFLICT), gh.label_history)
        self.assertTrue(gh.pinned_data(support.DIRTY_WORKTREE_ISSUE).get(fixtures.KEY_AWAITING_HUMAN))
        self.post.assert_not_called()

    def test_question_park_with_drift_stays_parked(self) -> None:
        # A `park_reason=None` `_on_question` shape could be a real agent
        # question or a "nothing to fix" remark; route neither by inspection.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.QUESTION_PARK_ISSUE, park_reason=None)
        with self._drift_patches(7):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.QUESTION_PARK_ISSUE))

        self.assertNotIn((support.QUESTION_PARK_ISSUE, fixtures.LABEL_RESOLVING_CONFLICT), gh.label_history)
        self.assertTrue(gh.pinned_data(support.QUESTION_PARK_ISSUE).get(fixtures.KEY_AWAITING_HUMAN))
        self.post.assert_not_called()
        self.recover.assert_not_called()

    def test_review_transient_drift_stays_parked(self) -> None:
        # In_review-route transient parks (`pending_fix_at` set) are
        # deliberately NOT auto-recovered: the round and watermark
        # semantics differ from the validating route.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(
            gh,
            support.REVIEW_TRANSIENT_ISSUE,
            pending_fix_at=support.PENDING_FIX_AT,
        )
        with self._drift_patches(4):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.REVIEW_TRANSIENT_ISSUE))

        self.assertNotIn((support.REVIEW_TRANSIENT_ISSUE, fixtures.LABEL_RESOLVING_CONFLICT), gh.label_history)
        self.assertTrue(gh.pinned_data(support.REVIEW_TRANSIENT_ISSUE).get(fixtures.KEY_AWAITING_HUMAN))
        self.post.assert_not_called()
        self.recover.assert_not_called()

    def test_silent_park_with_drift_stays_parked(self) -> None:
        # `agent_silent` is not in `_VALIDATING_TRANSIENT_PARK_REASONS`
        # (the silent-crash counter is the recovery channel, not drift)
        # so even with `pending_fix_at` unset the issue must stay parked.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.SILENT_PARK_ISSUE, park_reason="agent_silent")
        with self._drift_patches(3):
            _fixing._handle_fixing(gh, fixtures._TEST_SPEC, gh.get_issue(support.SILENT_PARK_ISSUE))

        self.assertNotIn((support.SILENT_PARK_ISSUE, fixtures.LABEL_RESOLVING_CONFLICT), gh.label_history)
        self.assertTrue(gh.pinned_data(support.SILENT_PARK_ISSUE).get(fixtures.KEY_AWAITING_HUMAN))
        self.post.assert_not_called()
        self.recover.assert_not_called()


class UnplacedBranchDriftRefusalTest(
    drift_support._FixingWorktreeDriftFixtureMixin,
    unittest.TestCase,
    fixing_support._FixingFixtureMixin,
):
    """What the drift reroute may never be handed: a branch nobody placed.

    The reroute is for a park whose transient condition keeps failing while the
    base moved under its worktree, and `resolving_conflict` behind it publishes
    what it reconciles. A park the branch READING withheld the clear from is the
    opposite claim -- the checkout may be carrying a commit no report describes
    -- so the recovery answers the two in different words and only the first
    reaches this road.
    """

    def test_an_unproven_checkout_is_not_rerouted(self) -> None:
        # The worktree fell behind base, which reroutes a stuck park, but the
        # tree at the issue's path is not proven the issue's own: its drift is
        # never read, and nothing is relabelled.
        gh = fakes.FakeGitHubClient()
        self._seed_parked_fixing(gh, support.BEHIND_BASE_ISSUE)
        refuted = _worktree_models.ProbeAnswer.REFUTED

        with self._drift_patches(2), patch.object(_evidence, "_checkout_identity", return_value=refuted):
            self.assertRaises(
                _naming.BranchRefused, _fixing._handle_fixing,
                gh, fixtures._TEST_SPEC, gh.get_issue(support.BEHIND_BASE_ISSUE),
            )

        self.assertEqual(gh.label_history, [])

    def test_an_unplaced_timeout_park_is_not_rerouted(self) -> None:
        # The timeout left the head where it found it, and the head it found is
        # a commit an earlier interrupted resume stranded: the pull request
        # stands somewhere else, so the base probe answers "on base" and the
        # local head differs from the PR head -- drift, as far as the reroute
        # can tell. The fetch behind the branch reading refused, so nothing
        # placed that checkout; rerouted anyway, the park comes down and
        # `resolving_conflict` publishes a head with no report debt staged for
        # it.
        gh, issue = self._seed(
            pr=self._open_pr(),
            extra_state={
                fixtures.KEY_AWAITING_HUMAN: True,
                fixtures.KEY_PARK_REASON: fixing_support.PARK_AGENT_TIMEOUT,
                fixing_support.PR_LAST_COMMENT_ID: fixing_support.TRANSIENT_PARK_WATERMARK,
                # The validating route, which is the one the silent recovery
                # answers a transient park on.
                fixing_support.PENDING_FIX_AT: None,
                fixing_support.PENDING_FIX_ISSUE_MAX_ID: None,
                fixing_support.PRE_DEV_FIX_SHA: fixtures.MEASURED_CANDIDATE_SHA,
            },
        )

        with (
            patch.object(config, fixing_support.DEBOUNCE_CONFIG, fixing_support.DEBOUNCE_SECONDS),
            patch.object(
                _worktree_paths, fixing_support.WORKTREE_PATH, return_value=Path(self._wt_dir),
            ),
            git_owners.seam_patch(COMMIT_COUNT, MagicMock(return_value=ON_BASE)),
        ):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
                head_shas=(fixtures.MEASURED_CANDIDATE_SHA,),
                authed_fetch_result=REFUSED_FETCH,
            )

        mocks[fixing_support.RUN_AGENT].assert_not_called()
        mocks[fixing_support.PUSH_BRANCH].assert_not_called()
        pinned_data = gh.pinned_data(fixing_support.ISSUE)
        # The park stands as the timeout filed it, with the anchor the tick
        # that can finally read the branch needs still recorded.
        self.assertTrue(pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
        self.assertEqual(pinned_data.get(fixtures.KEY_PARK_REASON), fixing_support.PARK_AGENT_TIMEOUT)
        self.assertEqual(pinned_data.get(fixing_support.PRE_DEV_FIX_SHA), fixtures.MEASURED_CANDIDATE_SHA)
        # No reroute: no label moved, no conflict counter seeded, and neither
        # the issue nor the pull request was told a thing.
        self.assertEqual(gh.label_history, [])
        self.assertIsNone(pinned_data.get(CONFLICT_ROUND))
        self.assertEqual(gh.posted_pr_comments, [])
        self.assertEqual(gh.posted_comments, [])
