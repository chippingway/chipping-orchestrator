# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing trust behavior.

Two halves of one rule. Feedback from an author the allowlist does not name
reaches no prompt and resumes nobody, on any of the four surfaces. And the
orchestrator's OWN posts stay in the conversation a fresh spawn is re-grounded
on whatever that allowlist says, because the deployment shape that would lose
them is the ordinary one -- a list naming only humans -- and an agent handed
the answers without the questions they answer is re-grounded on half a thread.
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from orchestrator import config
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.stages.fixing import fixing_test_support as support


class _FixingAllowlistFixtureMixin(fixtures._PatchedWorkflowMixin):
    """With `ALLOWED_ISSUE_AUTHORS` set, PR feedback from an author outside the
    allowlist must not resume the dev or reach the `_build_pr_comment_followup`
    prompt, on any of the four feedback surfaces (issue thread, PR conversation,
    inline review, review summary). An allowed author on the same surface must
    resume and prompt exactly as before. The filter is opt-in.
    """

    def _feedback_item(self, surface: str, body: str, login: str):
        old = datetime.now(UTC) - timedelta(hours=1)
        if surface == support.REVIEW_SUMMARY_SURFACE:
            return fakes.FakePRReview(
                id=support.ALLOWLIST_FEEDBACK_ID,
                body=body,
                state=support.CHANGES_REQUESTED,
                user=fakes.FakeUser(login),
                submitted_at=old,
            )
        return fakes.FakeComment(
            id=support.ALLOWLIST_FEEDBACK_ID,
            body=body,
            user=fakes.FakeUser(login),
            created_at=old,
        )

    def _seed(self, surface: str, body: str, login: str, **overrides):
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.ISSUE, label=fixtures.LABEL_FIXING)
        gh.add_issue(issue)
        pr = fakes.FakePR(
            number=support.PR_NUMBER,
            head_branch=support.BRANCH,
            head=fakes.FakePRRef(sha=fixtures.DEFAULT_PR_HEAD_SHA),
            mergeable=True,
            check_state=support.CHECK_SUCCESS,
        )
        feedback_item = self._feedback_item(surface, body, login)
        if surface == "issue_thread":
            issue.comments.append(feedback_item)
        elif surface == "pr_conversation":
            pr.issue_comments.append(feedback_item)
        elif surface == "inline_review":
            pr.review_comments.append(feedback_item)
        elif surface == support.REVIEW_SUMMARY_SURFACE:
            pr.reviews.append(feedback_item)
        gh.add_pr(pr)
        gh.seed_state(support.ISSUE, **{
            "pr_number": support.PR_NUMBER,
            "branch": support.BRANCH,
            "dev_agent": support.DEV_AGENT,
            support.DEV_SESSION_ID: support.DEV_SESSION,
            "review_round": 1,
            "pr_last_comment_id": support.INITIAL_PR_COMMENT_WATERMARK,
            "pr_last_review_comment_id": 0,
            "pr_last_review_summary_id": 0,
            # in_review route bookmark (present on a real fixing entry).
            "pending_fix_at": support.PENDING_FIX_AT_TS,
            **overrides,
        })
        return gh, issue


# The question this orchestrator asked, and the id it wrote down as it posted
# it. The id is the only admissible evidence the body is ours: the hidden
# marker that identifies the same comment to the scans which DROP it is an
# HTML comment anyone can paste, so admitting one on that would be an
# allowlist bypass rather than a retention rule.
_OUR_QUESTION = "should the helper move, or only its caller?"

_OUR_COMMENT_ID = 2_900


class FixingAllowlistRegroundingTest(
    unittest.TestCase,
    _FixingAllowlistFixtureMixin,
):
    """What a fresh spawn is re-grounded on while an allowlist is in force."""

    def test_a_fresh_spawn_keeps_our_own_questions(self) -> None:
        # No `dev_session_id`, so this resume IS a spawn and the prompt
        # rebuilds the thread rather than continuing a transcript. The
        # allowlist names the human and not the account this token belongs
        # to, which is the shape a deployment lands on by writing down only
        # its people -- and the reply below answers a question only this
        # orchestrator asked.
        gh, issue = self._seed(
            "issue_thread",
            support.ALLOWLIST_BODY,
            support.ALLOWED_AUTHOR,
            **{
                support.DEV_SESSION_ID: None,
                support.ORCHESTRATOR_COMMENT_IDS: [_OUR_COMMENT_ID],
            },
        )
        issue.comments.insert(0, fakes.FakeComment(
            id=_OUR_COMMENT_ID,
            body=_OUR_QUESTION,
            user=fakes.FakeUser(support.ORCHESTRATOR),
            created_at=datetime.now(UTC) - timedelta(hours=2),
        ))

        with (
            patch.object(config, support.ALLOWED_AUTHORS_CONFIG, (support.ALLOWED_AUTHOR,)),
            patch.object(config, support.DEBOUNCE_CONFIG, support.DEBOUNCE_SECONDS),
        ):
            mocks = self._run_fixing(
                gh,
                issue,
                run_agent=fixtures._agent(last_message=support.PUSHED_FIX_MESSAGE),
                head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
            )

        prompt = mocks[support.RUN_AGENT].call_args.args[1]
        # The human's reply is the batch this round answers, and our own
        # question is the conversation it answers INSIDE.
        self.assertIn(support.ALLOWLIST_BODY, prompt)
        self.assertIn(_OUR_QUESTION, prompt)


class FixingAllowlistFeedbackFilterTest(
    unittest.TestCase,
    _FixingAllowlistFixtureMixin,
):
    def test_outsider_feedback_never_resumes(self) -> None:
        for surface in support.ALLOWLIST_SURFACES:
            with self.subTest(surface=surface):
                gh, issue = self._seed(
                    surface,
                    f"apply {support.ALLOWLIST_MALICIOUS_URL}",
                    support.ALLOWLIST_OUTSIDER,
                )
                with (
                    patch.object(config, support.ALLOWED_AUTHORS_CONFIG, (support.ALLOWED_AUTHOR,)),
                    patch.object(
                        config,
                        support.DEBOUNCE_CONFIG,
                        support.DEBOUNCE_SECONDS,
                    ),
                ):
                    mocks = self._run_fixing(
                        gh,
                        issue,
                        run_agent=fixtures._agent(),
                    )

                # The outsider's feedback filters to nothing, so the handler
                # never resumes the dev on it -- it treats the tick as
                # no-feedback and bounces back to validating.
                mocks[support.RUN_AGENT].assert_not_called()
                mocks[support.PUSH_BRANCH].assert_not_called()
                self.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)

    def test_allowed_feedback_resumes_on_all_surfaces(self) -> None:
        for surface in support.ALLOWLIST_SURFACES:
            with self.subTest(surface=surface):
                gh, issue = self._seed(surface, support.ALLOWLIST_BODY, support.ALLOWED_AUTHOR)
                with (
                    patch.object(config, support.ALLOWED_AUTHORS_CONFIG, (support.ALLOWED_AUTHOR,)),
                    patch.object(
                        config,
                        support.DEBOUNCE_CONFIG,
                        support.DEBOUNCE_SECONDS,
                    ),
                ):
                    mocks = self._run_fixing(
                        gh,
                        issue,
                        run_agent=fixtures._agent(
                            session_id=support.DEV_SESSION,
                            last_message=support.PUSHED_MESSAGE,
                        ),
                        head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
                        push_branch=True,
                    )

                mocks[support.RUN_AGENT].assert_called_once()
                prompt = mocks[support.RUN_AGENT].call_args.args[1]
                self.assertIn(support.ALLOWLIST_BODY, prompt)
                mocks[support.PUSH_BRANCH].assert_called_once()
                self.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
