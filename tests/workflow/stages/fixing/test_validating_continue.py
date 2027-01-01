# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing validating continue behavior."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from orchestrator.workflow.engine import prompt_notes
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.agent_failure_values import (
    FIVE_HOUR_LIMIT_MESSAGE,
    FIVE_HOUR_LIMIT_QUESTION,
    WEEKLY_LIMIT_MESSAGE,
)
from tests.workflow.stages import implementing_fixing_test_cases as stage_cases
from tests.workflow.stages.fixing import fixing_test_support as support
from tests.workflow.stages.fixing.prompt_expectations import (
    only_prompt,
    pr_feedback_prompt,
    replayed_task,
)

_DIRTY_FILE_NAME = "orchestrator/uncommitted_work.py"
_DIRTY_CONTENT = "# reviewer fix the quota stopped half way\n"
# A developer command pinned with arguments the configured one lacks, so a
# retry that ran on the configuration instead would be told apart.
_PINNED_DEV_SPEC = "claude --model claude-opus-4-7"
_PINNED_DEV_ARGS = ("--model", "claude-opus-4-7")
_DEV_AGENT_KEY = "dev_agent"
_SILENT_PARK_COUNT = "silent_park_count"
_AGENT_RUNS_USED = "agent_runs_used"
# The reviewer's run and the developer's the quota stopped.
_RUNS_BEFORE_RETRY = 2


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
        gh.seed_state(support.ISSUE, **self._state)
        return gh, issue, self._pr


class _ValidatingContinueFixtureMixin(_ContinueCommandFixtureMixin):
    def _seed_validating_route_anchored_park(
        self,
        *,
        park_reason,
        reviewer_id: int = support.BATCH_PR_CONVERSATION_ID,
        command_id: int = support.COMMAND_COMMENT_ID,
    ):
        # #742 shape: a validating-route session-failure park (no
        # `pending_fix_at`, no `pending_fix_*_ids`) whose LONE replay anchor is
        # the reviewer-feedback PR comment recorded in
        # `pending_fix_reviewer_comment_id`. The reviewer comment is
        # orchestrator-authored, carries the hidden marker, and sits BELOW the
        # advanced watermark (so the per-tick rescan drops it) -- only the
        # anchor id re-surfaces it for the replay. A bare `/orchestrator
        # continue` sits ABOVE the watermark so the rescan sees it.
        issue = fakes.make_issue(support.ISSUE, label=fixtures.LABEL_FIXING)
        issue.comments.append(
            fakes.FakeComment(
                id=command_id,
                body=support.CONTINUE_COMMAND,
                user=fakes.FakeUser(support.DAVE),
            ),
        )
        reviewer = fakes.FakeComment(
            id=reviewer_id,
            body=(
                ":eyes: codex review (round 3/5) requested changes:\n\n"
                "please fix the last-frame-wins docstring\n\n"
                "<!--orchestrator-comment-->"
            ),
            user=fakes.FakeUser(support.ORCHESTRATOR),
        )
        pr = fakes.FakePR(
            number=support.PR_NUMBER,
            head_branch=support.BRANCH,
            head=fakes.FakePRRef(sha=fixtures.DEFAULT_PR_HEAD_SHA),
            mergeable=True,
            check_state=support.CHECK_SUCCESS,
            issue_comments=[reviewer],
        )
        gh = fakes.FakeGitHubClient()
        gh.add_issue(issue)
        gh.add_pr(pr)
        gh.seed_state(
            support.ISSUE,
            **{
                "pr_number": support.PR_NUMBER,
                "branch": support.BRANCH,
                "dev_agent": support.DEV_AGENT,
                support.DEV_SESSION_ID: support.POISONED_SESSION,
                support.REVIEW_ROUND: 2,
                fixtures.KEY_AWAITING_HUMAN: True,
                fixtures.KEY_PARK_REASON: park_reason,
                "silent_park_count": 2,
                support.PR_LAST_COMMENT_ID: support.ADVANCED_PR_COMMENT_WATERMARK,
                support.PR_LAST_REVIEW_COMMENT_ID: support.ADVANCED_REVIEW_COMMENT_WATERMARK,
                support.PR_LAST_REVIEW_SUMMARY_ID: support.ADVANCED_REVIEW_SUMMARY_WATERMARK,
                support.PENDING_FIX_REVIEWER_COMMENT_ID: reviewer_id,
                # No `pending_fix_at`, no `pending_fix_*_ids` -> validating route.
            },
        )
        return gh, issue, pr


def _reviewer_feedback(github):
    """The reviewer's CHANGES_REQUESTED comment, as the anchor re-fetches it."""
    return next(
        posted for posted in github.get_pr(support.PR_NUMBER).issue_comments
        if posted.id == support.BATCH_PR_CONVERSATION_ID
    )


def _assert_validating_retry_prompt(test_case) -> None:
    test_case.assertIsNone(
        test_case._call.kwargs["options"].resume_session_id,
    )
    test_case.assertIn(
        "please fix the last-frame-wins docstring",
        test_case._call.args[1],
    )
    # The reviewer anchor is what the dev is asked to act on; the bare command
    # that asked for the retry is not, or the task would read as "implement
    # /orchestrator continue".
    test_case.assertNotIn(
        support.CONTINUE_COMMAND, support.dev_task_section(test_case._call.args[1]),
    )


def _assert_validating_retry_outcome(test_case, github) -> None:
    _assert_validating_retry_prompt(test_case)
    test_case.assertFalse(
        stage_cases.posted_comment_contains(github, support.NO_PRESERVED_MESSAGE),
    )
    test_case._pinned_data = github.pinned_data(support.ISSUE)
    test_case.assertEqual(
        test_case._pinned_data.get(support.DEV_SESSION_ID),
        support.FRESH_SESSION,
    )
    test_case.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), github.label_history)
    test_case.assertFalse(
        test_case._pinned_data.get(fixtures.KEY_AWAITING_HUMAN),
    )
    test_case.assertIsNone(
        test_case._pinned_data.get(fixtures.KEY_PARK_REASON),
    )
    test_case.assertEqual(
        test_case._pinned_data.get(support.REVIEW_ROUND),
        3,
    )
    test_case.assertIsNone(
        test_case._pinned_data.get(
            support.PENDING_FIX_REVIEWER_COMMENT_ID,
        ),
    )
    # Kept out of the task, still consumed: the watermark advances past the
    # command comment so it does not re-fire next tick.
    test_case.assertGreaterEqual(
        test_case._pinned_data.get(support.PR_LAST_COMMENT_ID),
        support.COMMAND_COMMENT_ID,
    )


class ValidatingContinueCommandTest(
    unittest.TestCase,
    _ValidatingContinueFixtureMixin,
):
    def test_validating_anchor_replays_feedback(self) -> None:
        # #742: a validating-route park after a session limit, with the reviewer
        # feedback anchored in `pending_fix_reviewer_comment_id`. A bare
        # `/orchestrator continue` must REPLAY that reviewer feedback on a fresh
        # session -- not refuse with "no preserved PR-feedback batch".
        for reason in (support.PARK_AGENT_SILENT, support.PARK_AGENT_TIMEOUT, support.PARK_AGENT_EXECUTION_FAILED):
            with self.subTest(reason=reason):
                gh, issue, _pr = self._seed_validating_route_anchored_park(
                    park_reason=reason,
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

                # Dev invoked once; the poisoned session is dropped so the
                # retry is a FRESH spawn (no resume id) grounded on the branch.
                self._mocks[support.RUN_AGENT].assert_called_once()
                self._call = self._mocks[support.RUN_AGENT].call_args
                _assert_validating_retry_outcome(self, gh)

    def test_an_ack_does_not_answer_the_review(self) -> None:
        # The automated reviewer asked for a concrete change, so the developer
        # saying there is nothing to do is not an answer to it. The in_review
        # route's `ACK:` fast path is not offered here: the round parks for a
        # human with its replay anchor intact rather than returning the pull
        # request to review as ready.
        github, issue, _pr = self._seed_validating_route_anchored_park(
            park_reason=support.PARK_AGENT_TIMEOUT,
        )

        mocks = self._run_fixing(
            github,
            issue,
            run_agent=fixtures._agent(
                session_id=support.FRESH_SESSION,
                last_message="ACK: the branch already does this",
            ),
            head_shas=(fixtures.MEASURED_CANDIDATE_SHA, fixtures.MEASURED_CANDIDATE_SHA),
        )

        # The replay hands the developer the reviewer's own CHANGES_REQUESTED
        # feedback, entire and alone -- the real automated request, re-fetched
        # by the anchor the validating route recorded for it, and never the
        # bare command that asked for the retry.
        self.assertEqual(
            replayed_task(only_prompt(mocks)),
            pr_feedback_prompt([_reviewer_feedback(github)]),
        )
        pinned_data = github.pinned_data(support.ISSUE)
        self.assertNotIn((support.ISSUE, fixtures.LABEL_IN_REVIEW), github.label_history)
        self.assertTrue(pinned_data.get(fixtures.KEY_AWAITING_HUMAN))
        self.assertEqual(
            pinned_data.get(support.PENDING_FIX_REVIEWER_COMMENT_ID),
            support.BATCH_PR_CONVERSATION_ID,
        )

    def test_command_with_guidance_is_not_swallowed(self) -> None:
        # A PR-conversation comment mixing real guidance with a
        # `/orchestrator continue` line IS the command (exact-line match), so
        # on an eligible in_review park it REPLAYS the preserved batch on a
        # fresh session -- and carries the accompanying guidance verbatim
        # (reaching the dev directly, not just via the fresh-spawn preamble
        # that omits PR-conversation comments), so nothing is dropped.
        gh, issue, _pr = self._seed_parked_with_batch(
            support._ContinueSeed(
                park_reason=support.PARK_AGENT_SILENT,
                command_body=("please handle the PR conv case\n/orchestrator continue"),
                command_on_pr_conversation=True,
            ),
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
        self._agent_call = self._mocks[support.RUN_AGENT].call_args
        self._prompt = self._agent_call.args[1]
        # The accompanying guidance is NOT dropped ...
        self.assertIn("please handle the PR conv case", self._prompt)
        # ... AND the preserved batch is replayed (the issue requirement the
        # bare-continue path would have missed).
        for batch_body in support.PRESERVED_BATCH_BODIES:
            self.assertIn(batch_body, self._prompt)
        # Replayed on a fresh session (poisoned one dropped), no refusal note.
        self.assertIsNone(
            self._agent_call.kwargs["options"].resume_session_id,
        )
        self.assertFalse(
            any(
                support.NO_PRESERVED_MESSAGE in comment_body or "needs your" in comment_body
                for _, comment_body in gh.posted_comments
            )
        )


class ValidatingQuotaParkContinueTest(unittest.TestCase, fixtures._PatchedWorkflowMixin):
    """The developer handed a reviewer's change request stops on its
    account's quota (the weekly one of #1796, the five-hour one of #2426),
    leaving the fix half written in the checkout. That notice is the CLI's,
    not a question, so the round parks retryably with everything the retry
    needs kept, and a tick nobody answered launches nothing. The bare
    `/orchestrator continue` the park asks for, once the quota resets, replays
    the reviewer's request on a fresh session of the pinned command over that
    same checkout instead of being refused as an unanswered question. A real
    question that merely quotes the notice stays one the bare command cannot
    answer.
    """

    def test_quota_park_continue_replays(self) -> None:
        for notice in (WEEKLY_LIMIT_MESSAGE, FIVE_HOUR_LIMIT_MESSAGE):
            with self.subTest(notice=notice):
                # --- Tick 1: the reviewer asks for a change; the quota stops the dev.
                self._stop_the_developer(notice)
                reviewer = self._assert_retryable_quota_park(notice)

                # --- Tick 2: nobody has answered, so nothing is retried or said.
                parked = self._github.pinned_data(support.ISSUE)
                said = len(self._github.posted_comments)
                self._fixing_tick(command=False)[support.RUN_AGENT].assert_not_called()
                self.assertEqual(self._github.pinned_data(support.ISSUE), parked)
                self.assertEqual(len(self._github.posted_comments), said)

                # --- Tick 3: the bare command after the reset retries the round.
                self._assert_retry_taken(self._fixing_tick(command=True), reviewer)

    def test_question_quote_refuses_continue(self) -> None:
        self._stop_the_developer(FIVE_HOUR_LIMIT_QUESTION)
        self.assertEqual(self._park_events(), [("fixing", "agent_question")])
        self.assertIn("needs your input", self._github.posted_comments[-1][1])
        anchor = self._github.pinned_data(support.ISSUE).get(support.PENDING_FIX_REVIEWER_COMMENT_ID)
        self.assertIsNotNone(anchor)

        self._fixing_tick(command=True)[support.RUN_AGENT].assert_not_called()
        self.assertTrue(stage_cases.posted_comment_contains(self._github, "needs your actual guidance"))
        pinned_data = self._github.pinned_data(support.ISSUE)
        self.assertEqual(
            (
                pinned_data.get(fixtures.KEY_AWAITING_HUMAN),
                pinned_data.get(fixtures.KEY_PARK_REASON),
                pinned_data.get(_SILENT_PARK_COUNT),
                pinned_data.get(support.PENDING_FIX_REVIEWER_COMMENT_ID),
            ),
            (True, None, 0, anchor),
        )
        self.assertNotIn((support.ISSUE, fixtures.LABEL_VALIDATING), self._github.label_history)

    def _stop_the_developer(self, last_message: str) -> None:
        """Tick 1 on a `validating` issue: the reviewer requests changes, and
        the developer's run on them ends in `last_message` with no commit,
        its fix left half written in the checkout."""
        self._github = fakes.FakeGitHubClient()
        self._issue = fakes.make_issue(support.ISSUE, label=fixtures.LABEL_VALIDATING)
        self._github.add_issue(self._issue)
        self._github.add_pr(
            fakes.FakePR(
                number=support.PR_NUMBER,
                head_branch=support.BRANCH,
                head=fakes.FakePRRef(sha=fixtures.DEFAULT_PR_HEAD_SHA),
                mergeable=True,
                check_state=support.CHECK_SUCCESS,
            ),
        )
        self._github.seed_state(
            support.ISSUE,
            pr_number=support.PR_NUMBER,
            branch=support.BRANCH,
            dev_agent=_PINNED_DEV_SPEC,
            dev_session_id=support.DEV_SESSION,
            review_round=0,
        )
        self._worktree = Path(tempfile.mkdtemp(prefix="fixing-quota-wt-"))
        self.addCleanup(shutil.rmtree, self._worktree, ignore_errors=True)
        dirty_file = self._worktree / _DIRTY_FILE_NAME
        dirty_file.parent.mkdir(parents=True)
        dirty_file.write_text(_DIRTY_CONTENT)
        self._run_validating(
            self._github,
            self._issue,
            run_agent=[
                fixtures._agent(session_id="rev-sess", last_message=fixtures.REVIEW_CHANGES_REQUESTED_MESSAGE),
                fixtures._agent(session_id=support.DEV_SESSION, last_message=last_message),
            ],
            head_shas=[fixtures.DEFAULT_PR_HEAD_SHA, fixtures.DEFAULT_PR_HEAD_SHA],
            dirty_files=[_DIRTY_FILE_NAME],
            issue_checkout=self._worktree,
            issue_worktree=self._worktree,
        )

    def _fixing_tick(self, *, command: bool):
        """One fixing tick over the parked round, after a trusted bare
        `/orchestrator continue` where `command` says one was posted."""
        if command:
            self._issue.comments.append(
                fakes.FakeComment(
                    id=max(comment.id for comment in self._issue.comments) + 1,
                    body=support.CONTINUE_COMMAND,
                    user=fakes.FakeUser(support.DAVE),
                ),
            )
        return self._run_fixing(
            self._github,
            self._issue,
            run_agent=fixtures._agent(session_id=support.FRESH_SESSION, last_message=support.PUSHED_FIX_MESSAGE),
            head_shas=(fixtures.DEFAULT_PR_HEAD_SHA, fixtures.MEASURED_CANDIDATE_SHA),
            issue_checkout=self._worktree,
            issue_worktree=self._worktree,
        )

    def _park_events(self) -> list[tuple]:
        return [
            (record.get("stage"), record.get("reason"))
            for record in self._github.recorded_events
            if record.get("event") == fixtures.EVENT_PARK_AWAITING_HUMAN
        ]

    def _assert_retryable_quota_park(self, notice: str):
        """The park tick 1 leaves, and the reviewer comment it is anchored on."""
        self.assertEqual(self._park_events(), [("fixing", "agent_session_limit")])
        self.assertEqual(self._github.label_history, [(support.ISSUE, fixtures.LABEL_FIXING)])
        pinned_data = self._github.pinned_data(support.ISSUE)
        # `agent_silent` is the retryable reason the continue command keys
        # off, and the streak it advances is what rotates a session that
        # keeps stopping; the anchor, PR and branch are what the replay is
        # rebuilt from, and the pinned command what it runs on. Both runs
        # the round spent stay charged.
        self.assertEqual(
            (
                pinned_data.get(fixtures.KEY_AWAITING_HUMAN),
                pinned_data.get(fixtures.KEY_PARK_REASON),
                pinned_data.get(_SILENT_PARK_COUNT),
                pinned_data.get("pr_number"),
                pinned_data.get("branch"),
                pinned_data.get(_DEV_AGENT_KEY),
                pinned_data.get(_AGENT_RUNS_USED),
            ),
            (
                True, support.PARK_AGENT_SILENT, 1, support.PR_NUMBER, support.BRANCH,
                _PINNED_DEV_SPEC, _RUNS_BEFORE_RETRY,
            ),
        )
        notice_comment = self._github.posted_comments[-1][1]
        for expected in (fixtures.SESSION_LIMIT_PHRASE, support.CONTINUE_COMMAND, f"> {notice}"):
            self.assertIn(expected, notice_comment)
        self.assertNotIn("needs your input", notice_comment)
        return next(
            posted for posted in self._github.get_pr(support.PR_NUMBER).issue_comments
            if posted.id == pinned_data.get(support.PENDING_FIX_REVIEWER_COMMENT_ID)
        )

    def _assert_retry_taken(self, mocks, reviewer) -> None:
        """Exactly the reviewer's request and the request to score its item, on a
        fresh spawn of the developer's pinned command in the checkout still
        holding the unfinished fix, charged as one more run, and back in review."""
        scored = prompt_notes._finding_assessments_note(1)
        self.assertEqual(
            replayed_task(only_prompt(mocks)), f"{pr_feedback_prompt([reviewer])}\n\n{scored}",
        )
        agent_call = mocks[support.RUN_AGENT].call_args
        options = agent_call.kwargs["options"]
        self.assertEqual(
            (agent_call.args[0], options.extra_args, agent_call.args[2], options.resume_session_id),
            (support.DEV_AGENT, _PINNED_DEV_ARGS, self._worktree, None),
        )
        self.assertEqual((self._worktree / _DIRTY_FILE_NAME).read_text(), _DIRTY_CONTENT)
        self.assertFalse(stage_cases.posted_comment_contains(self._github, "needs your actual guidance"))
        pinned_data = self._github.pinned_data(support.ISSUE)
        self.assertEqual(
            (
                pinned_data.get(fixtures.KEY_AWAITING_HUMAN),
                pinned_data.get(fixtures.KEY_PARK_REASON),
                pinned_data.get(support.DEV_SESSION_ID),
                pinned_data.get(support.PENDING_FIX_REVIEWER_COMMENT_ID),
                pinned_data.get(_DEV_AGENT_KEY),
                pinned_data.get(_AGENT_RUNS_USED),
            ),
            (False, None, support.FRESH_SESSION, None, _PINNED_DEV_SPEC, _RUNS_BEFORE_RETRY + 1),
        )
        self.assertIn((support.ISSUE, fixtures.LABEL_VALIDATING), self._github.label_history)
