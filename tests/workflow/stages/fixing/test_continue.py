# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing continue behavior."""

from __future__ import annotations

import unittest

from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.stages import implementing_fixing_test_cases as stage_cases
from tests.workflow.stages.fixing import fixing_test_support as support


class _ContinueCommandFixtureMixin(fixtures._PatchedWorkflowMixin):
    """`/orchestrator continue` retries a `fixing` park caused by a
    session-limit / session-failure reason (`agent_silent` / `agent_timeout` /
    `agent_execution_failed`).
    On the in_review route it replays the PRESERVED review-feedback batch on a
    FRESH dev session rather than resuming on the command text -- the
    geserdugarov/lance-open-source#23 shape where a generic continue lost the
    latest review feedback. On the validating route (no replayable batch) and
    for parks that still need real human guidance, it is refused rather than
    resumed on the command text. A comment mixing guidance with the command
    line is left as ordinary feedback so its guidance is never dropped.
    """

    def _seed_parked_with_batch(
        self,
        seed: support._ContinueSeed,
    ):
        # Batch feedback spans all three surfaces and sits BELOW the advanced
        # watermarks -- the shape after a poisoned/timed-out resume already
        # advanced past it. `_reconstruct_pending_fix_batch` re-fetches it
        # from the preserved `pending_fix_*_ids`. The `/orchestrator continue`
        # comment sits ABOVE the issue watermark so the per-tick rescan
        # surfaces it as fresh feedback. `pending_fix_at=None` +
        # `with_batch_ids=False` models a validating-route park (no batch).
        issue = fakes.make_issue(support.ISSUE, label=fixtures.LABEL_FIXING)
        issue.comments.append(
            fakes.FakeComment(
                id=support.BATCH_ISSUE_ID,
                body="fix the null check",
                user=fakes.FakeUser(support.CAROL),
            ),
        )
        command = fakes.FakeComment(
            id=seed.command_id,
            body=seed.command_body,
            user=fakes.FakeUser(support.DAVE),
        )
        if not seed.command_on_pr_conversation:
            issue.comments.append(command)
        for comment in seed.extra_issue_comments:
            issue.comments.append(comment)
        pr_conv = [
            fakes.FakeComment(
                id=support.BATCH_PR_CONVERSATION_ID,
                body="handle the edge case",
                user=fakes.FakeUser(support.ALICE),
            ),
        ]
        if seed.command_on_pr_conversation:
            pr_conv.append(command)
        self._pr = fakes.FakePR(
            number=support.PR_NUMBER,
            head_branch=support.BRANCH,
            head=fakes.FakePRRef(sha=fixtures.DEFAULT_PR_HEAD_SHA),
            mergeable=True,
            check_state=support.CHECK_SUCCESS,
            issue_comments=pr_conv,
            review_comments=[
                fakes.FakeComment(
                    id=support.BATCH_INLINE_ID,
                    body="rename the temp var",
                    user=fakes.FakeUser(support.BOB),
                ),
            ],
            reviews=[
                fakes.FakePRReview(
                    id=support.BATCH_SUMMARY_ID,
                    body="please address the review",
                    state=support.CHANGES_REQUESTED,
                ),
            ],
        )
        gh = fakes.FakeGitHubClient()
        gh.add_issue(issue)
        gh.add_pr(self._pr)
        self._state = {
            "pr_number": support.PR_NUMBER,
            "branch": support.BRANCH,
            "dev_agent": support.DEV_AGENT,
            support.DEV_SESSION_ID: support.POISONED_SESSION,
            support.REVIEW_ROUND: 1,
            fixtures.KEY_AWAITING_HUMAN: True,
            fixtures.KEY_PARK_REASON: seed.park_reason,
            "silent_park_count": seed.silent_park_count,
            # Watermarks advanced PAST the batch.
            support.PR_LAST_COMMENT_ID: support.ADVANCED_PR_COMMENT_WATERMARK,
            support.PR_LAST_REVIEW_COMMENT_ID: support.ADVANCED_REVIEW_COMMENT_WATERMARK,
            support.PR_LAST_REVIEW_SUMMARY_ID: support.ADVANCED_REVIEW_SUMMARY_WATERMARK,
        }
        if seed.pending_fix_at is not None:
            self._state[support.PENDING_FIX_AT] = seed.pending_fix_at
        if seed.with_batch_ids:
            self._state.update(
                {
                    support.PENDING_FIX_ISSUE_IDS: list(support.BATCH_ISSUE_IDS),
                    support.PENDING_FIX_ISSUE_MAX_ID: support.BATCH_PR_CONVERSATION_ID,
                    support.PENDING_FIX_REVIEW_IDS: [support.BATCH_INLINE_ID],
                    support.PENDING_FIX_REVIEW_MAX_ID: support.BATCH_INLINE_ID,
                    support.PENDING_FIX_REVIEW_SUMMARY_IDS: list(support.BATCH_SUMMARY_IDS),
                    support.PENDING_FIX_REVIEW_SUMMARY_MAX_ID: support.BATCH_SUMMARY_ID,
                }
            )
        self._state.update(seed.bookmarks)
        gh.seed_state(support.ISSUE, **self._state)
        return gh, issue, self._pr


def _assert_replayed_prompt(test_case) -> None:
    for body in support.PRESERVED_BATCH_BODIES:
        test_case.assertIn(body, test_case._prompt)
    # The bare command is a control signal, not work: the replay renders what
    # it is handed as PR feedback to act on, so the command line must not
    # reach the task the dev is given.
    test_case.assertNotIn(
        support.CONTINUE_COMMAND, support.dev_task_section(test_case._prompt),
    )
    test_case.assertIsNone(
        test_case._call.kwargs["options"].resume_session_id,
    )


def _assert_replayed_state(test_case, github) -> None:
    test_case._pinned_data = github.pinned_data(support.ISSUE)
    test_case.assertEqual(
        test_case._pinned_data.get(support.DEV_SESSION_ID),
        support.FRESH_SESSION,
    )
    test_case.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), github.label_history)
    test_case.assertEqual(test_case._pinned_data.get(support.REVIEW_ROUND), 0)
    test_case.assertIsNone(test_case._pinned_data.get(support.PENDING_FIX_AT))
    test_case.assertIsNone(
        test_case._pinned_data.get(support.PENDING_FIX_ISSUE_IDS),
    )
    test_case.assertEqual(
        test_case._pinned_data.get(support.PR_LAST_COMMENT_ID),
        support.COMMAND_COMMENT_ID,
    )
    test_case.assertFalse(
        test_case._pinned_data.get(fixtures.KEY_AWAITING_HUMAN),
    )
    test_case.assertIsNone(test_case._pinned_data.get(fixtures.KEY_PARK_REASON))


class OrchestratorContinueCommandTest(
    unittest.TestCase,
    _ContinueCommandFixtureMixin,
):
    def test_session_error_park_replays_saved_batch(self) -> None:
        # Session-failure reasons (agent_silent, agent_timeout, agent_execution_failed):
        # the command drops the poisoned session and replays the FULL preserved
        # batch on a fresh spawn, then the pushed fix routes back to `validating`
        # with the round reset.
        for reason in (support.PARK_AGENT_SILENT, support.PARK_AGENT_TIMEOUT, support.PARK_AGENT_EXECUTION_FAILED):
            with self.subTest(reason=reason):
                gh, issue, _pr = self._seed_parked_with_batch(
                    support._ContinueSeed(park_reason=reason),
                )

                self._mocks = self._run_fixing(
                    gh,
                    issue,
                    run_agent=fixtures._agent(
                        session_id=support.FRESH_SESSION,
                        last_message=support.PUSHED_FIX_MESSAGE,
                    ),
                    head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
                )

                self._mocks[support.RUN_AGENT].assert_called_once()
                self._call = self._mocks[support.RUN_AGENT].call_args
                self._prompt = self._call.args[1]
                _assert_replayed_prompt(self)
                _assert_replayed_state(self, gh)

    def test_refuses_continue_on_question_park(self) -> None:
        # A real agent question / dirty worktree parks with `park_reason=None`.
        # A generic continue carries none of the answer, so refuse: stay
        # parked, consume the command so the refusal does not re-fire, and
        # leave the preserved batch intact for a genuine human reply.
        #
        # What "consume" means is the surface the command was posted on and no
        # other. The two share GitHub's IssueComment numbering and share no
        # reader: a command typed into the pull request is not something the
        # issue thread delivered, so recording it there would answer a reply
        # nobody wrote.
        for on_the_pull_request in (False, True):
            with self.subTest(on_the_pull_request=on_the_pull_request):
                gh, issue, _pr = self._seed_parked_with_batch(
                    support._ContinueSeed(
                        park_reason=None,
                        command_on_pr_conversation=on_the_pull_request,
                    ),
                )

                mocks = self._run_fixing(gh, issue, run_agent=fixtures._agent())

                mocks[support.RUN_AGENT].assert_not_called()
                self._pinned_data = gh.pinned_data(support.ISSUE)
                self.assertTrue(self._pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
                self.assertNotIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
                self.assertEqual(
                    self._pinned_data.get(support.PR_LAST_COMMENT_ID), support.COMMAND_COMMENT_ID,
                )
                self.assertEqual(
                    self._pinned_data.get(fixtures.LAST_ACTION_COMMENT_ID),
                    None if on_the_pull_request else support.COMMAND_COMMENT_ID,
                )
                self.assertEqual(
                    self._pinned_data.get(support.PENDING_FIX_ISSUE_IDS),
                    list(support.BATCH_ISSUE_IDS),
                )
                self.assertTrue(
                    stage_cases.posted_comment_contains(
                        gh,
                        "/orchestrator continue",
                        "guidance",
                    ),
                )

    def test_refuses_continue_when_no_preserved_batch(self) -> None:
        # Eligible reason but nothing on file that names the batch: the
        # bookmarks gone, the max ids alone, or lists too damaged to read. A
        # bare continue would strand the review feedback, so refuse rather
        # than resume on the command text: no session is launched, only the
        # command is recorded as answered, and neither review surface moves
        # over a batch nobody replayed.
        for bookmarks in (
            (),
            (
                (support.PENDING_FIX_ISSUE_MAX_ID, support.BATCH_PR_CONVERSATION_ID),
                (support.PENDING_FIX_REVIEW_MAX_ID, support.BATCH_INLINE_ID),
                (support.PENDING_FIX_REVIEW_SUMMARY_MAX_ID, support.BATCH_SUMMARY_ID),
            ),
            (
                (support.PENDING_FIX_ISSUE_IDS, [str(support.BATCH_ISSUE_ID)]),
                (support.PENDING_FIX_REVIEW_IDS, [True]),
                (support.PENDING_FIX_REVIEW_SUMMARY_IDS, support.BATCH_SUMMARY_ID),
            ),
        ):
            with self.subTest(bookmarks=bookmarks):
                self._assert_refused_over(bookmarks)

    def test_continue_with_feedback_resumes_normally(self) -> None:
        # A `/orchestrator continue` posted ALONGSIDE genuine guidance on an
        # unsafe park is NOT intercepted: the other comment is the real answer
        # the park was waiting on, so the normal awaiting-human resume runs on
        # the live session.
        genuine = fakes.FakeComment(
            id=support.GUIDED_COMMENT_ID,
            body="use option B, not A",
            user=fakes.FakeUser(support.DAVE),
        )
        gh, issue, _pr = self._seed_parked_with_batch(
            support._ContinueSeed(
                park_reason=None,
                extra_issue_comments=(genuine,),
                silent_park_count=0,
            ),
        )

        self._mocks = self._run_fixing(
            gh,
            issue,
            run_agent=fixtures._agent(
                session_id=support.POISONED_SESSION,
                last_message=support.PUSHED_FIX_MESSAGE,
            ),
            head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
        )

        self._mocks[support.RUN_AGENT].assert_called_once()
        call = self._mocks[support.RUN_AGENT].call_args
        self.assertIn("use option B", call.args[1])
        # Live session resumed (not dropped) -- this is a real dev question.
        self.assertEqual(call.kwargs["options"].resume_session_id, support.POISONED_SESSION)

    def test_validating_error_refuses_continue(self) -> None:
        # A validating-route park (no `pending_fix_at`, no preserved batch, and
        # no `pending_fix_reviewer_comment_id` anchor) on a session-failure
        # reason must NOT resume the dev on the bare command text. With nothing
        # to replay it is refused: no agent spawn, command consumed, issue stays
        # parked. This is the #742 negative case -- the anchor is absent.
        for reason in (support.PARK_AGENT_SILENT, support.PARK_AGENT_TIMEOUT):
            with self.subTest(reason=reason):
                gh, issue, _pr = self._seed_parked_with_batch(
                    support._ContinueSeed(
                        park_reason=reason,
                        pending_fix_at=None,
                        with_batch_ids=False,
                    ),
                )

                self._mocks = self._run_fixing(
                    gh,
                    issue,
                    run_agent=fixtures._agent(),
                )

                self._mocks[support.RUN_AGENT].assert_not_called()
                self._pinned_data = gh.pinned_data(support.ISSUE)
                self.assertTrue(self._pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
                self.assertEqual(self._pinned_data.get(fixtures.KEY_PARK_REASON), reason)
                self.assertNotIn((support.ISSUE, fixtures.LABEL_VALIDATING), gh.label_history)
                self.assertEqual(self._pinned_data.get(support.PR_LAST_COMMENT_ID), support.COMMAND_COMMENT_ID)
                self.assertTrue(
                    stage_cases.posted_comment_contains(gh, support.NO_PRESERVED_MESSAGE),
                )

    def _assert_refused_over(self, bookmarks: tuple) -> None:
        gh, issue, _pr = self._seed_parked_with_batch(
            support._ContinueSeed(
                park_reason=support.PARK_AGENT_SILENT,
                with_batch_ids=False,
                bookmarks=bookmarks,
            ),
        )

        mocks = self._run_fixing(
            gh,
            issue,
            run_agent=fixtures._agent(),
        )

        mocks[support.RUN_AGENT].assert_not_called()
        self._pinned_data = gh.pinned_data(support.ISSUE)
        self.assertTrue(self._pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
        self.assertEqual(self._pinned_data.get(fixtures.KEY_PARK_REASON), support.PARK_AGENT_SILENT)
        self.assertEqual(self._pinned_data.get(support.PR_LAST_COMMENT_ID), support.COMMAND_COMMENT_ID)
        self.assertEqual(
            (
                self._pinned_data.get(support.PR_LAST_REVIEW_COMMENT_ID),
                self._pinned_data.get(support.PR_LAST_REVIEW_SUMMARY_ID),
            ),
            (support.ADVANCED_REVIEW_COMMENT_WATERMARK, support.ADVANCED_REVIEW_SUMMARY_WATERMARK),
        )
        self.assertTrue(
            stage_cases.posted_comment_contains(gh, support.NO_PRESERVED_MESSAGE),
        )
