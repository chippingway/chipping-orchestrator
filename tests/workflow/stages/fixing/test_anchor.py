# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing anchor behavior."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator import config
from orchestrator.workflow.engine import conversation_prompts as _conversation_prompts
from orchestrator.workflow.stages.fixing import bookmarks as _bookmarks, continue_command as _continue_command
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.stages.fixing import fixing_test_support as support


class _ReviewerAnchorFixtureMixin:
    def _pr_with_reviewer_anchor(
        self,
        *,
        anchor_id: int = support.BATCH_PR_CONVERSATION_ID,
    ):
        # Validating-route shape: no `pending_fix_*_ids`, no `pending_fix_at`,
        # just the orchestrator-authored reviewer-feedback PR comment whose id
        # the validating handoff recorded. It carries the hidden
        # orchestrator marker like the real post, so a rescan would filter it --
        # only the anchor id re-surfaces it for the replay.
        issue = fakes.make_issue(support.ISSUE, label=fixtures.LABEL_FIXING)
        reviewer = fakes.FakeComment(
            id=anchor_id,
            body=(
                ":eyes: codex review (round 1/3) requested changes:\n\n"
                "please fix the docstring ordering\n\n<!--orchestrator-comment-->"
            ),
            user=fakes.FakeUser(support.ORCHESTRATOR),
        )
        pr = fakes.FakePR(
            number=support.PR_NUMBER,
            head_branch=support.BRANCH,
            head=fakes.FakePRRef(sha=fixtures.DEFAULT_PR_HEAD_SHA),
            issue_comments=[reviewer],
        )
        gh = fakes.FakeGitHubClient()
        gh.add_issue(issue)
        gh.add_pr(pr)
        return gh, issue, pr


class ReviewerAnchorReconstructionTest(
    unittest.TestCase,
    _ReviewerAnchorFixtureMixin,
):
    def test_validating_route_restores_anchor(self) -> None:
        # No id lists / no `pending_fix_at`; the lone anchor is the recorded
        # reviewer PR comment. Reconstruction must re-fetch it by id even
        # though it is orchestrator-authored and the watermark has advanced.
        gh, issue, pr = self._pr_with_reviewer_anchor()
        gh.seed_state(
            support.ISSUE,
            pr_last_comment_id=support.ADVANCED_PR_COMMENT_WATERMARK,
            pending_fix_reviewer_comment_id=support.BATCH_PR_CONVERSATION_ID,
        )
        state = gh.read_pinned_state(issue)

        batch = _continue_command._reconstruct_pending_fix_batch(gh, issue, pr, state).all_items

        self.assertEqual(
            [feedback_item.id for feedback_item in batch],
            [support.BATCH_PR_CONVERSATION_ID],
        )
        self._prompt = _conversation_prompts._build_pr_comment_followup(batch)
        self.assertIn("please fix the docstring ordering", self._prompt)

    def test_anchor_survives_author_allowlist(self) -> None:
        # The anchor is the orchestrator's own reviewer output, so it must be
        # replayed even when the allowlist does NOT list the orchestrator's
        # login -- it is prepended OUTSIDE `filter_trusted`.
        gh, issue, pr = self._pr_with_reviewer_anchor()
        gh.seed_state(
            support.ISSUE,
            pr_last_comment_id=support.ADVANCED_PR_COMMENT_WATERMARK,
            pending_fix_reviewer_comment_id=support.BATCH_PR_CONVERSATION_ID,
        )
        state = gh.read_pinned_state(issue)

        with patch.object(config, support.ALLOWED_AUTHORS_CONFIG, (support.ALLOWED_AUTHOR,)):
            batch = _continue_command._reconstruct_pending_fix_batch(gh, issue, pr, state).all_items

        self.assertEqual(
            [feedback_item.id for feedback_item in batch],
            [support.BATCH_PR_CONVERSATION_ID],
        )

    def test_pending_fix_at_ignores_anchor(self) -> None:
        # A stale anchor left behind by an earlier validating park must NOT be
        # prepended to an in_review-route batch (`pending_fix_at` set): the
        # route discriminator gates it out.
        gh, issue, pr = self._pr_with_reviewer_anchor()
        gh.seed_state(
            support.ISSUE,
            pr_last_comment_id=support.ADVANCED_PR_COMMENT_WATERMARK,
            pending_fix_at=support.PENDING_FIX_AT_TS,
            pending_fix_reviewer_comment_id=support.BATCH_PR_CONVERSATION_ID,
        )
        state = gh.read_pinned_state(issue)

        self.assertEqual(
            _continue_command._reconstruct_pending_fix_batch(gh, issue, pr, state).all_items, [],
        )

    def test_missing_anchor_comment_yields_empty(self) -> None:
        # The anchor id points at a comment that no longer exists (deleted, or
        # a PR read that returned without it): reconstruction yields an empty
        # batch so the caller's refusal holds.
        gh, issue, pr = self._pr_with_reviewer_anchor()
        gh.seed_state(
            support.ISSUE,
            pr_last_comment_id=support.ADVANCED_PR_COMMENT_WATERMARK,
            pending_fix_reviewer_comment_id=support.MISSING_ANCHOR_ID,
        )
        state = gh.read_pinned_state(issue)

        self.assertEqual(
            _continue_command._reconstruct_pending_fix_batch(gh, issue, pr, state).all_items, [],
        )

    def test_id_set_reads_the_list_alone(self) -> None:
        from orchestrator.github.pinned_state import PinnedState

        # The recorded list is the batch, read verbatim -- the max id beside it
        # says nothing about which members it had.
        listed = PinnedState(
            state_data={support.ID_LIST_KEY: [3, 1, 2], support.MAX_ID_KEY: 9},
        )
        self.assertEqual(_bookmarks._pending_fix_id_set(listed, support.ID_LIST_KEY), {1, 2, 3})
        # Nothing stands in for a list that is missing, empty, or damaged: not
        # the max id, not a lone id, and not the members of a list that do
        # read. A string or a float is no id, and neither is a bool, which is
        # an int subclass a stray `True` would read as id 1.
        for recorded in (
            {support.MAX_ID_KEY: 9},
            {support.ID_LIST_KEY: []},
            {support.ID_LIST_KEY: None},
            {support.ID_LIST_KEY: 9},
            {support.ID_LIST_KEY: "9"},
            {support.ID_LIST_KEY: ["9"]},
            {support.ID_LIST_KEY: [9.0]},
            {support.ID_LIST_KEY: [True]},
            {support.ID_LIST_KEY: [3, "4"]},
        ):
            with self.subTest(recorded=recorded):
                unread = PinnedState(state_data=recorded)
                self.assertEqual(_bookmarks._pending_fix_id_set(unread, support.ID_LIST_KEY), set())

    def test_clear_bookmarks_clears_batch_id_lists(self) -> None:
        from orchestrator.github.pinned_state import PinnedState

        state = PinnedState(
            state_data={
                support.PENDING_FIX_AT: support.PENDING_FIX_AT_TS,
                support.PENDING_FIX_ISSUE_MAX_ID: support.BATCH_PR_CONVERSATION_ID,
                support.PENDING_FIX_REVIEW_MAX_ID: support.BATCH_INLINE_SECOND_ID,
                support.PENDING_FIX_REVIEW_SUMMARY_MAX_ID: support.BATCH_SUMMARY_ID,
                support.PENDING_FIX_ISSUE_IDS: list(support.BATCH_ISSUE_IDS),
                support.PENDING_FIX_REVIEW_IDS: list(support.BATCH_INLINE_IDS),
                support.PENDING_FIX_REVIEW_SUMMARY_IDS: list(support.BATCH_SUMMARY_IDS),
                support.PENDING_FIX_REVIEWER_COMMENT_ID: support.BATCH_PR_CONVERSATION_ID,
            }
        )

        _bookmarks._clear_pending_fix_bookmarks(state)

        for key in (
            support.PENDING_FIX_AT,
            support.PENDING_FIX_ISSUE_MAX_ID,
            support.PENDING_FIX_REVIEW_MAX_ID,
            support.PENDING_FIX_REVIEW_SUMMARY_MAX_ID,
            support.PENDING_FIX_ISSUE_IDS,
            support.PENDING_FIX_REVIEW_IDS,
            support.PENDING_FIX_REVIEW_SUMMARY_IDS,
            support.PENDING_FIX_REVIEWER_COMMENT_ID,
        ):
            self.assertIsNone(state.get(key))
