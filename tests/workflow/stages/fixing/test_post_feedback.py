# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing post feedback behavior."""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from orchestrator import config
from tests.support import fakes
from tests.workflow import fixtures, published_reports
from tests.workflow.stages import implementing_fixing_test_cases as stage_cases
from tests.workflow.stages.fixing import fixing_test_support as support

HISTORICAL_BODY = "some old discussion from implementing"
TRIGGER_BODY = "please rename foo"


class FixingPostFeedbackRoutingTest(unittest.TestCase, support._FixingFixtureMixin):
    def test_review_fix_resets_round_to_zero(self) -> None:
        # Companion to the test above: the in_review->fixing route
        # (which sets `pending_fix_at` when fresh PR feedback lands after
        # reviewer approval) MUST reset `review_round` to 0 on a pushed
        # fix. The previous reviewer round was APPROVED so the new fix
        # starts a fresh round-count.
        long_ago = datetime.now(UTC) - timedelta(hours=1)
        comment = fakes.FakeComment(
            id=support.TRIGGER_ID,
            body=support.FIX_FEEDBACK,
            user=fakes.FakeUser(support.ALICE),
            created_at=long_ago,
        )
        pr = self._open_pr()
        scenario = stage_cases.IssueScenario(
            *self._seed(
                pr=pr,
                issue_comments=[comment],
                extra_state={support.REVIEW_ROUND: 2},
            )
        )
        # `_seed` already sets `pending_fix_at` (modeling the in_review
        # route); confirm before asserting the reset.
        self.assertIsNotNone(scenario.github.pinned_data(support.ISSUE).get(support.PENDING_FIX_AT))

        with patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS):
            self._run_fixing(
                scenario.github,
                scenario.issue,
                run_agent=fixtures._agent(
                    session_id=support.DEV_SESSION,
                    last_message=support.PUSHED_MESSAGE,
                ),
                head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
                push_branch=True,
            )

        pinned_data = scenario.github.pinned_data(support.ISSUE)
        # Reset to 0 since the previous round was APPROVED.
        self.assertEqual(pinned_data.get(support.REVIEW_ROUND), 0)
        self.assertIsNone(pinned_data.get(support.PENDING_FIX_AT))

    # --- no unread feedback at all --------------------------------------

    def test_no_unread_feedback_returns_to_validating(self) -> None:
        # Defensive recovery: if the rescan finds nothing (watermarks
        # already cover the bookmarks), there is no fix work to do.
        # Bounce the label back to `validating` so the reviewer
        # re-evaluates and the issue is not stranded in `fixing`.
        pr = self._open_pr()
        gh, issue = self._seed(
            pr=pr,
            extra_state={
                # Watermark already past the recorded bookmark.
                support.PR_LAST_COMMENT_ID: support.TRANSIENT_PARK_WATERMARK,
                support.PENDING_FIX_ISSUE_MAX_ID: 4900,
            },
        )

        with patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
            )

        mocks[support.RUN_AGENT].assert_not_called()
        self.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
        self.assertNotIn((support.ISSUE, fixtures.LABEL_DOCUMENTING), gh.label_history)
        pinned_data = gh.pinned_data(support.ISSUE)
        self.assertIsNone(pinned_data.get(support.PENDING_FIX_AT))
        self.assertIsNone(pinned_data.get(support.PENDING_FIX_ISSUE_MAX_ID))

    # --- PR fetch failure bails this tick instead of crashing -----------

    def test_open_issue_pr_error_bails_cleanly(self) -> None:
        # If `gh.get_pr` raises for an open `fixing` issue, the handler
        # used to fall through into the rescan with `pr=None` and crash
        # at `gh.pr_conversation_comments_after(pr, ...)`. The guard
        # should bail the tick gracefully so the next poll re-fetches.
        pr = self._open_pr()
        gh, issue = self._seed(pr=pr)
        # Replace `get_pr` so the call raises. PyGithub-side failures
        # (rate limit, 5xx, network blip) are typically transient.
        with patch.object(gh, "get_pr", side_effect=RuntimeError("github api down")), patch.object(
            config,
            support.DEBOUNCE_CONFIG,
            support.DEBOUNCE_SECONDS,
        ):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
            )

        # No agent spawn, no label change, no park comment -- just a
        # quiet bail so the next tick retries.
        mocks[support.RUN_AGENT].assert_not_called()
        self.assertEqual(gh.label_history, [])
        self.assertEqual(gh.posted_comments, [])
        self.assertFalse(gh.pinned_data(support.ISSUE).get(fixtures.KEY_AWAITING_HUMAN))

    def test_only_edited_prior_guidance_is_repeated(
        self,
    ) -> None:
        # `_handle_in_review` can route to `fixing` with
        # `pr_last_comment_id` still unset (a manual relabel path). The issue
        # thread is then bounded by the stretch of it developer prompts were
        # handed alone: above the floor the first spawn recorded, through
        # `last_action_comment_id`, everything has been in a developer prompt
        # already, so the rescan drops it rather than re-feeding the whole
        # history as fresh feedback. That stretch is NOT a floor for the pull
        # request -- see `test_issue_only_consumption` for the PR comment
        # numbered below it that has to surface.
        for edit in (None, "Keep the old command available as an alias."):
            with self.subTest(edit=edit):
                prompt = self._rescanned_with_floor(0, edit=edit)
                self.assertIn(TRIGGER_BODY, prompt)
                self.assertNotIn(HISTORICAL_BODY, prompt)
                if edit is not None:
                    self.assertIn(edit, prompt)

    def test_a_comment_the_first_prompt_cut_is_fed(self) -> None:
        # The same thread, whose first prompt's excerpt bound left the
        # historical comment out: the floor that spawn recorded stands on it,
        # so it is below the reply boundary and still unread, and the round
        # quotes it beside the comment that triggered it.
        prompt = self._rescanned_with_floor(support.HISTORICAL_COMMENT_ID)

        self.assertIn(TRIGGER_BODY, prompt)
        self.assertIn(HISTORICAL_BODY, prompt)

    # --- orchestrator comments are filtered from the rescan -------------

    def test_park_comment_filtered_from_rescan(self) -> None:
        # A prior tick may have posted an orchestrator comment with id
        # past the watermark. The rescan filters orchestrator-authored
        # comments (by recorded id AND by hidden body marker) so a HITL
        # ping does not re-trigger a dev resume.
        from orchestrator.workflow.engine.comments import _ORCH_COMMENT_MARKER

        orch_comment = fakes.FakeComment(
            id=support.ORCHESTRATOR_PARK_COMMENT_ID,
            body=f":bell: ready for review/merge\n\n{_ORCH_COMMENT_MARKER}",
            user=fakes.FakeUser(support.ORCHESTRATOR),
            created_at=datetime.now(UTC) - timedelta(hours=1),
        )
        pr = self._open_pr()
        gh, issue = self._seed(
            pr=pr,
            issue_comments=[orch_comment],
            extra_state={
                # Watermark already past the bookmark so the rescan
                # only sees the orchestrator-authored comment.
                support.PR_LAST_COMMENT_ID: 2010,
                support.PENDING_FIX_ISSUE_MAX_ID: support.TRIGGER_ID,
            },
        )

        with patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(),
            )

        mocks[support.RUN_AGENT].assert_not_called()
        # No new feedback -> bounce back to validating (rather than
        # treating the orchestrator's own comment as fresh feedback).
        self.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)

    def _rescanned_with_floor(self, floor: int, *, edit: str | None = None) -> str:
        """The prompt a fix round quotes over a thread delivered above `floor` through 1000."""
        long_ago = datetime.now(UTC) - timedelta(hours=1)
        pr = self._open_pr()
        scenario = stage_cases.IssueScenario(
            *self._seed(
                pr=pr,
                issue_comments=[
                    fakes.FakeComment(
                        id=support.HISTORICAL_COMMENT_ID,
                        body=HISTORICAL_BODY,
                        user=fakes.FakeUser(support.ALICE),
                        created_at=long_ago,
                    ),
                ],
                extra_state={
                    # No `pr_last_comment_id` at all -- a manual relabel
                    # straight into `workflow:fixing` that in_review never
                    # initialized.
                    support.PR_LAST_COMMENT_ID: None,
                    # The reply boundary a park on validating left above
                    # the historical comment, and the stretch the prompts
                    # recorded as delivered: from the floor the first spawn
                    # recorded through that boundary.
                    "last_action_comment_id": 1000,
                    "delivered_after_comment_id": floor,
                    "delivered_through_comment_id": 1000,
                },
            )
        )
        published_reports.publishes_the_report(scenario.github, scenario.issue)
        if edit is not None:
            scenario.issue.comments[0].edit(edit)
        scenario.issue.comments.append(fakes.FakeComment(
            id=support.TRIGGER_ID, body=TRIGGER_BODY, user=fakes.FakeUser(support.ALICE), created_at=long_ago,
        ))

        with patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS):
            mocks = self._run_fixing(
                scenario.github,
                scenario.issue,
                run_agent=fixtures._agent(
                    session_id=support.DEV_SESSION,
                    last_message=support.PUSHED_MESSAGE,
                ),
                head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
            )

        mocks[support.RUN_AGENT].assert_called_once()
        return mocks[support.RUN_AGENT].call_args.args[1]
