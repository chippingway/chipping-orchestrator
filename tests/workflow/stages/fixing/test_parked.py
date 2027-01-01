# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing parked behavior."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator import config
from orchestrator.git.worktrees import paths as _worktree_paths
from tests.workflow import fixtures
from tests.workflow.stages.fixing import fixing_test_support as support


class FixingParkIsolationTest(unittest.TestCase, support._FixingFixtureMixin):
    def test_review_timeout_park_not_recovered(
        self,
    ) -> None:
        # Regression: the transient recovery branch must NOT fire on
        # the in_review->fixing route (discriminator: `pending_fix_at`
        # is set). `_handle_fixing` advances the PR-feedback watermarks
        # past the human's comment on a timed-out resume so the dev
        # does not replay it; silently clearing `agent_timeout` here
        # would consume that human PR feedback without applying a fix
        # and bounce the issue back to `validating`, where the reviewer
        # would re-approve over unread human feedback.
        pr = self._open_pr()
        gh, issue = self._seed(
            pr=pr,
            extra_state={
                fixtures.KEY_AWAITING_HUMAN: True,
                fixtures.KEY_PARK_REASON: support.PARK_AGENT_TIMEOUT,
                support.PR_LAST_COMMENT_ID: support.TRANSIENT_PARK_WATERMARK,
                # in_review route DID set this -- we are mid-fix on a
                # human PR comment.
                support.PENDING_FIX_AT: support.PENDING_FIX_AT_TS,
                support.PENDING_FIX_ISSUE_MAX_ID: support.TRIGGER_ID,
                support.REVIEW_ROUND: 0,
                # before-SHA equals current HEAD -- the timed-out dev
                # produced no commit. The shared helper would otherwise
                # report "cleared" and the handler would relabel back
                # to validating.
                support.PRE_DEV_FIX_SHA: fixtures.DEFAULT_PR_HEAD_SHA,
            },
        )

        with (
            patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS),
            patch.object(_worktree_paths, support.WORKTREE_PATH, return_value=support.TEMP_ROOT),
        ):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
                head_shas=(fixtures.DEFAULT_PR_HEAD_SHA,),
                push_branch=True,
            )

        # No recovery attempt: the dev was not respawned and no push
        # was attempted on the gated path.
        mocks[support.RUN_AGENT].assert_not_called()
        mocks[support.PUSH_BRANCH].assert_not_called()
        pinned_data = gh.pinned_data(support.ISSUE)
        # Park flags preserved -- the route waits for a human comment.
        self.assertTrue(pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
        self.assertEqual(pinned_data.get(fixtures.KEY_PARK_REASON), support.PARK_AGENT_TIMEOUT)
        # Stayed on `fixing`; did NOT relabel.
        self.assertNotIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
        # Bookmark untouched so the in_review semantics survive into
        # the next tick after the human replies.
        self.assertEqual(
            pinned_data.get(support.PENDING_FIX_AT),
            support.PENDING_FIX_AT_TS,
        )

    def test_review_push_park_not_recovered(
        self,
    ) -> None:
        # Same gate, push_failed flavor: on the in_review route a
        # deferred --force-with-lease push must NOT be retried here
        # because the shared helper's `pushed` branch bumps
        # `review_round`, while the in_review route resets it to 0 on
        # the eventual push success (the previous reviewer round was
        # APPROVED). Letting the helper run would mis-account the
        # round under MAX_REVIEW_ROUNDS.
        pr = self._open_pr()
        gh, issue = self._seed(
            pr=pr,
            extra_state={
                fixtures.KEY_AWAITING_HUMAN: True,
                fixtures.KEY_PARK_REASON: support.PARK_PUSH_FAILED,
                support.PR_LAST_COMMENT_ID: support.TRANSIENT_PARK_WATERMARK,
                support.PENDING_FIX_AT: support.PENDING_FIX_AT_TS,
                support.PENDING_FIX_ISSUE_MAX_ID: support.TRIGGER_ID,
                support.REVIEW_ROUND: 0,
            },
        )

        with (
            patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS),
            patch.object(_worktree_paths, support.WORKTREE_PATH, return_value=support.TEMP_ROOT),
        ):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
                push_branch=True,
            )

        mocks[support.PUSH_BRANCH].assert_not_called()
        pinned_data = gh.pinned_data(support.ISSUE)
        # Park preserved; waits for human input.
        self.assertTrue(pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
        self.assertEqual(pinned_data.get(fixtures.KEY_PARK_REASON), support.PARK_PUSH_FAILED)
        self.assertNotIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
        # Bookmark and round unchanged.
        self.assertEqual(
            pinned_data.get(support.PENDING_FIX_AT),
            support.PENDING_FIX_AT_TS,
        )
        self.assertEqual(pinned_data.get(support.REVIEW_ROUND), 0)

    def test_nontransient_park_stays_silent(self) -> None:
        # Park reasons that REQUIRE a human comment to unstick (an
        # agent question, a dirty worktree) must not be silently
        # recovered. The handler returns early as before.
        pr = self._open_pr()
        gh, issue = self._seed(
            pr=pr,
            extra_state={
                fixtures.KEY_AWAITING_HUMAN: True,
                # Not a transient reason; the dev raised a question and
                # the human needs to answer.
                fixtures.KEY_PARK_REASON: support.PARK_AGENT_QUESTION,
                support.PR_LAST_COMMENT_ID: support.TRANSIENT_PARK_WATERMARK,
                support.PENDING_FIX_AT: None,
                support.PENDING_FIX_ISSUE_MAX_ID: None,
                support.REVIEW_ROUND: 1,
            },
        )

        with (
            patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS),
            patch.object(_worktree_paths, support.WORKTREE_PATH, return_value=support.TEMP_ROOT),
        ):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
                push_branch=True,
            )

        mocks[support.RUN_AGENT].assert_not_called()
        mocks[support.PUSH_BRANCH].assert_not_called()
        pinned_data = gh.pinned_data(support.ISSUE)
        # Unchanged park.
        self.assertTrue(pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
        self.assertEqual(pinned_data.get(fixtures.KEY_PARK_REASON), support.PARK_AGENT_QUESTION)
        self.assertEqual(pinned_data.get(support.REVIEW_ROUND), 1)
        self.assertNotIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
