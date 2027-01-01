# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Tests for fixing terminal routing behavior."""

from __future__ import annotations

import unittest

from orchestrator.workflow.engine import issue_processing as _issue_processing
from tests.support import fakes
from tests.workflow import fixtures
from tests.workflow.stages.fixing import (
    fixing_routing_test_support as support,
)


def _assert_missing_pr_park_event(test_case, github) -> None:
    test_case.assertTrue(
        github.pinned_data(support.MISSING_PR_ISSUE).get(fixtures.KEY_AWAITING_HUMAN),
    )
    events_for_issue = [
        event
        for event in github.recorded_events
        if event.get("issue") == support.MISSING_PR_ISSUE and event.get("event") == "park_awaiting_human"
    ]
    test_case.assertEqual(len(events_for_issue), 1)
    test_case.assertEqual(
        events_for_issue[0].get("reason"),
        "missing_pr_number",
    )
    test_case.assertEqual(github.label_history, [])


class FixingTerminalRoutingTest(unittest.TestCase, fixtures._PatchedWorkflowMixin):
    def test_missing_pr_parks_awaiting_human(self) -> None:
        # A manual relabel directly to `fixing` without a recorded
        # `pr_number` cannot drive the dev-resume path (no PR to push
        # against). Park once, surfacing the misconfiguration to a
        # human; the label is left in place so the operator can fix
        # the relabel.
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.MISSING_PR_ISSUE, label=fixtures.LABEL_FIXING)
        gh.add_issue(issue)

        _issue_processing._process_issue(gh, fixtures._TEST_SPEC, issue)

        self.assertEqual(len(gh.posted_comments), 1)
        issue_number, body = gh.posted_comments[0]
        self.assertEqual(issue_number, support.MISSING_PR_ISSUE)
        self.assertIn(fixtures.LABEL_IN_REVIEW, body)
        self.assertIn("pr_number", body)
        _assert_missing_pr_park_event(self, gh)

    def test_missing_pr_park_is_idempotent(
        self,
    ) -> None:
        # A second tick on an already-parked no-PR fixing issue must
        # not re-post the parking comment -- otherwise every polling
        # tick would spam the issue.
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.IDEMPOTENT_PARK_ISSUE, label=fixtures.LABEL_FIXING)
        gh.add_issue(issue)
        gh.seed_state(support.IDEMPOTENT_PARK_ISSUE, awaiting_human=True)

        _issue_processing._process_issue(gh, fixtures._TEST_SPEC, issue)

        self.assertEqual(gh.posted_comments, [])
        self.assertEqual(gh.write_state_calls, 0)

    def test_closed_issue_without_pr_is_skipped(self) -> None:
        # A closed-`fixing` issue with no recorded PR (manual relabel from
        # an early stage, no PR opened) cannot be finalized via the
        # PR-state arcs. The handler must NOT park (parking a closed issue
        # would spam a parking comment on a terminated thread); it leaves
        # the label alone and lets the operator relabel manually.
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.CLOSED_WITHOUT_PR_ISSUE, label=fixtures.LABEL_FIXING)
        issue.closed = True
        gh.add_issue(issue)

        _issue_processing._process_issue(gh, fixtures._TEST_SPEC, issue)

        self.assertEqual(gh.posted_comments, [])
        self.assertEqual(gh.write_state_calls, 0)
        self.assertEqual(gh.label_history, [])

    def test_external_merge_finalizes_closed_issue(self) -> None:
        # The headline closed-sweep contract: a human merges the PR with
        # `Resolves #N` while the issue is labeled `fixing`. The issue
        # auto-closes; the closed-issue sweep yields it; the handler must
        # finalize to `done`, stamp `merged_at`, close (already closed),
        # and run branch cleanup -- otherwise the issue sits closed +
        # `fixing` forever.
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.MERGED_ISSUE, label=fixtures.LABEL_FIXING)
        issue.closed = True
        gh.add_issue(issue)
        pr = fakes.FakePR(
            number=support.MERGED_PR,
            head_branch=fixtures._issue_branch(support.MERGED_ISSUE),
            head=fakes.FakePRRef(sha=support.PR_HEAD_SHA),
            merged=True,
            state=support.STATE_CLOSED,
        )
        gh.add_pr(pr)
        gh.seed_state(
            support.MERGED_ISSUE, pr_number=pr.number,
            branch=fixtures._issue_branch(support.MERGED_ISSUE),
        )

        mocks = self._run(
            lambda: _issue_processing._process_issue(gh, fixtures._TEST_SPEC, issue),
            run_agent=fixtures._agent(),
        )

        self.assertIn((support.MERGED_ISSUE, fixtures.LABEL_DONE), gh.label_history)
        self.assertIn("merged_at", gh.pinned_data(support.MERGED_ISSUE))
        mocks["_cleanup_terminal_branch"].assert_called_once_with(
            gh,
            fixtures._TEST_SPEC,
            support.MERGED_ISSUE,
            branch=fixtures._issue_branch(support.MERGED_ISSUE),
        )

    def test_closed_unmerged_pr_finalizes_issue(
        self,
    ) -> None:
        # Mirror branch: PR was closed without merging while the issue
        # was in `fixing`. Handler must flip to `rejected`, stamp
        # `closed_without_merge_at`, and run branch cleanup.
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.UNMERGED_ISSUE, label=fixtures.LABEL_FIXING)
        issue.closed = True
        gh.add_issue(issue)
        pr = fakes.FakePR(
            number=support.UNMERGED_PR,
            head_branch=fixtures._issue_branch(support.UNMERGED_ISSUE),
            head=fakes.FakePRRef(sha=support.PR_HEAD_SHA),
            merged=False,
            state=support.STATE_CLOSED,
        )
        gh.add_pr(pr)
        gh.seed_state(
            support.UNMERGED_ISSUE, pr_number=pr.number,
            branch=fixtures._issue_branch(support.UNMERGED_ISSUE),
        )

        mocks = self._run(
            lambda: _issue_processing._process_issue(gh, fixtures._TEST_SPEC, issue),
            run_agent=fixtures._agent(),
        )

        self.assertIn((support.UNMERGED_ISSUE, fixtures.LABEL_REJECTED), gh.label_history)
        self.assertIn("closed_without_merge_at", gh.pinned_data(support.UNMERGED_ISSUE))
        mocks["_cleanup_terminal_branch"].assert_called_once_with(
            gh,
            fixtures._TEST_SPEC,
            support.UNMERGED_ISSUE,
            branch=fixtures._issue_branch(support.UNMERGED_ISSUE),
        )

    def test_closed_issue_is_in_pollable_sweep(self) -> None:
        # The closed-issue sweep has to include `fixing` so the handler
        # can finalize an externally-merged PR to `done` even when
        # `Resolves #N` already closed the issue.
        gh = fakes.FakeGitHubClient()
        open_impl = fakes.make_issue(support.OPEN_POLLABLE_ISSUE, label=fixtures.LABEL_IMPLEMENTING)
        closed_fixing = fakes.make_issue(support.CLOSED_POLLABLE_ISSUE, label=fixtures.LABEL_FIXING)
        closed_fixing.closed = True
        for pollable_issue in (open_impl, closed_fixing):
            gh.add_issue(pollable_issue)

        numbers = {issue.number for issue in gh.list_pollable_issues()}
        self.assertEqual(numbers, {support.OPEN_POLLABLE_ISSUE, support.CLOSED_POLLABLE_ISSUE})

    def test_auto_merge_skips_fixing_label(self) -> None:
        # Headline merge-safeguard contract: an approved + mergeable PR
        # whose linked issue is labeled `fixing` MUST NOT reach a terminal
        # flip. The orchestrator is permanently manual-merge-only -- its
        # client has no merge call -- and the dispatcher routes `fixing`
        # to `_handle_fixing` (not `_handle_in_review`), so the in_review
        # ready path never runs here.
        gh = fakes.FakeGitHubClient()
        issue = fakes.make_issue(support.AUTO_MERGE_ISSUE, label=fixtures.LABEL_FIXING)
        gh.add_issue(issue)
        pr = fakes.FakePR(
            number=support.AUTO_MERGE_PR,
            head_branch=fixtures._issue_branch(support.AUTO_MERGE_ISSUE),
            head=fakes.FakePRRef(sha=support.PR_HEAD_SHA),
            mergeable=True,
            check_state="success",
            approved=True,
        )
        gh.add_pr(pr)
        gh.seed_state(
            support.AUTO_MERGE_ISSUE,
            pr_number=pr.number,
            branch=fixtures._issue_branch(support.AUTO_MERGE_ISSUE),
            dev_agent=support.BACKEND_CLAUDE,
            dev_session_id=support.DEV_SESSION,
            pr_last_comment_id=support.INITIAL_COMMENT_WATERMARK,
            pr_last_review_comment_id=0,
            pr_last_review_summary_id=0,
            # Pending feedback recorded by the prior in_review tick.
            pending_fix_at=support.PENDING_FIX_AT,
            pending_fix_issue_max_id=support.ISSUE_FEEDBACK_ID,
        )

        self._run(
            lambda: _issue_processing._process_issue(gh, fixtures._TEST_SPEC, issue),
            run_agent=fixtures._agent(),
        )

        # No flip to done -- the dispatcher routed to fixing, so the
        # in_review ready path never ran.
        self.assertNotIn((support.AUTO_MERGE_ISSUE, fixtures.LABEL_DONE), gh.label_history)
