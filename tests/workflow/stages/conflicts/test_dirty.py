# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from orchestrator.git import commands as _git_commands
from orchestrator.git.base_sync import pre_pr as _base_sync_pre_pr
from orchestrator.workflow.engine import guards as _guards
from tests.support import task_snapshots
from tests.workflow.fixtures import (
    _TEST_SPEC,
    _agent,
)
from tests.workflow.stages.conflicts.conflicts_test_support import (
    RESOLVED_HEAD_SHA,
    _ResolvingConflictMixin,
)

CONFLICT_ISSUE = 200
PUSH_BRANCH = "_push_branch"
AWAITING_HUMAN = "awaiting_human"
LABEL_VALIDATING = "workflow:validating"
EVENT_KEY = "event"
PARK_AWAITING_HUMAN = "park_awaiting_human"
ROUTE_KEY = "route"
CONFLICT_ROUND_KEY = "conflict_round"
PR_NUMBER_KEY = "pr_number"


_LINE = task_snapshots.snapshot_line("Resolve the conflict.")
_EXAMPLE = task_snapshots.snapshot_line("A quoted task description.")
# A question opening on an indented fence, quoted stripped as any reply is once the snapshot before it is set aside.
_QUESTION = f"   ```text\n   {_EXAMPLE}\n   ```\nWhich change should I keep?"


class ResolvingConflictDirtyParkingTest(unittest.TestCase, _ResolvingConflictMixin):
    """Drive `_handle_resolving_conflict` through the dirty-worktree and
    rebase-in-progress parking branches: any leftover uncommitted edits or
    an unfinished rebase must park awaiting human rather than push an
    incomplete tree.
    """

    def test_dirty_worktree_parks_for_human(self) -> None:
        gh, issue = self._seed()[:2]

        merge_mock = MagicMock(return_value=(False, ["a.py"]))
        git_mock = MagicMock(return_value=MagicMock(returncode=0, stdout="", stderr=""))
        # Note: the mixin's `_run` patches `_worktree_dirty_files` itself,
        # so wire dirty_files through the kwarg rather than a separate
        # outer patch (which `_run`'s patch would override).
        with (
            patch.object(_base_sync_pre_pr, "_rebase_base_into_worktree", merge_mock),
            patch.object(_git_commands, "_git", git_mock),
            patch.object(
                _git_commands,
                "_git_hardened",
                git_mock,
            ),
        ):
            mocks = self._run_resolving_conflict(
                gh,
                issue,
                run_agent=_agent(
                    session_id="dev-sess",
                    last_message="halfway there",
                ),
                push_branch=True,
                head_shas=["beforehead", "after"],
                dirty_files=["a.py"],
            )

        mocks[PUSH_BRANCH].assert_not_called()
        self.assertTrue(gh.pinned_data(CONFLICT_ISSUE).get(AWAITING_HUMAN))
        self.assertNotIn((CONFLICT_ISSUE, LABEL_VALIDATING), gh.label_history)
        self._assert_refusal_correlated(gh)

    def test_rebase_in_progress_parks_without_push(self) -> None:
        task_snapshots.check_collection(self, self._assert_rebase_park)

    def test_recovered_commits_park_without_push(self) -> None:
        # Crash recovery with leftover dirty files: a previous tick
        # committed a resolution but ALSO left uncommitted edits, then
        # crashed before the dirty check ran. Pushing now would publish
        # a SHA that silently omits the leftover edits, and the reviewer
        # at validating would later run on a tree that does not match
        # the PR. Park instead.
        gh, issue, _ = self._seed()

        merge_mock = MagicMock(return_value=(True, []))

        with patch.object(_base_sync_pre_pr, "_rebase_base_into_worktree", merge_mock):
            mocks = self._run_resolving_conflict(
                gh,
                issue,
                run_agent=_agent(),
                push_branch=True,
                branch_ahead_behind=(1, 0),
                dirty_files=["leftover.py"],
            )
        # No push, no merge attempt, no label flip.
        mocks[PUSH_BRANCH].assert_not_called()
        merge_mock.assert_not_called()
        self.assertNotIn((CONFLICT_ISSUE, LABEL_VALIDATING), gh.label_history)
        self.assertTrue(gh.pinned_data(CONFLICT_ISSUE).get(AWAITING_HUMAN))
        last_comment = gh.posted_comments[-1][1]
        self.assertIn("uncommitted", last_comment)

    def test_new_commit_rebase_parks_without_push(self) -> None:
        # Clean rebase produced a new HEAD but the
        # worktree carries pre-existing dirty files. Pushing the merge
        # rebased branch without those edits would publish an incomplete branch.
        gh, issue, _ = self._seed()
        mocks, _, _ = self._run_with_merge(
            gh,
            issue,
            merge_succeeded=True,
            head_shas=["beforehead", RESOLVED_HEAD_SHA],
            push_branch=True,
            dirty_files=["leftover.py"],
        )
        mocks[PUSH_BRANCH].assert_not_called()
        self.assertNotIn((CONFLICT_ISSUE, LABEL_VALIDATING), gh.label_history)
        state = gh.pinned_data(CONFLICT_ISSUE)
        self.assertTrue(state.get(AWAITING_HUMAN))

    def test_noop_rebase_parks_without_label_flip(self) -> None:
        # Clean no-op rebase (HEAD didn't change because base hadn't
        # moved) but the worktree carries dirty files. The reviewer
        # at validating reads the worktree directly, so flipping with a
        # dirty tree would let the agent vote on something that does NOT
        # match the PR head. Park instead.
        gh, issue, _ = self._seed()
        mocks, _, _ = self._run_with_merge(
            gh,
            issue,
            merge_succeeded=True,
            head_shas=["samehead", "samehead"],
            push_branch=True,
            dirty_files=["leftover.py"],
        )
        mocks[PUSH_BRANCH].assert_not_called()
        self.assertNotIn((CONFLICT_ISSUE, LABEL_VALIDATING), gh.label_history)
        state = gh.pinned_data(CONFLICT_ISSUE)
        self.assertTrue(state.get(AWAITING_HUMAN))

    def _assert_rebase_park(self, path):
        gh, issue, _ = self._seed()
        self._seed_with_baseline_hash(gh, issue)
        mocks, _, _ = self._run_with_merge(
            gh, issue, merge_succeeded=False, conflicted_files=["a.py"],
            head_shas=["beforehead", "after"], push_branch=True, rebase_in_progress=True,
            run_agent_result=_agent(session_id="dev-sess", last_message=f"{_LINE}\n\n{_QUESTION}"),
            analytics_log_path=path,
        )
        mocks[PUSH_BRANCH].assert_not_called()
        pinned = gh.pinned_data(CONFLICT_ISSUE)
        self.assertTrue(pinned.get(AWAITING_HUMAN))
        self.assertNotIn((CONFLICT_ISSUE, LABEL_VALIDATING), gh.label_history)
        notice = gh.posted_comments[-1][1]
        self.assertIn("rebase is still in progress", notice)
        self.assertIn(f"> {_QUESTION.strip()}".replace("\n", "\n> "), notice)
        self.assertNotIn(_LINE, notice)
        _assert_rebase_snapshot(self, path, pinned["user_content_hash"])

    def _assert_refusal_correlated(self, gh) -> None:
        """The refusal names the road that reached it and the round it ran in.

        The round is the one the resume was handed, not the durable counter:
        the rebase loop advances that on the success path alone, so a park
        reading it back would report the round before the one that just ran.
        """
        park = next(
            event for event in gh.recorded_events
            if event[EVENT_KEY] == PARK_AWAITING_HUMAN
        )
        self.assertEqual(park[ROUTE_KEY], _guards._ROUTE_CONFLICT_RESUME)
        self.assertEqual(park[CONFLICT_ROUND_KEY], 0)
        self.assertEqual(park[PR_NUMBER_KEY], self.pr_number)


def _assert_rebase_snapshot(case, path, baseline: str) -> None:
    expected = [("task_snapshot", "no_marker")] if path else []
    case.assertEqual(task_snapshots.verdicts(path), expected)
    for record in task_snapshots.observations(path):
        case.assertEqual(record["stage"], "resolving_conflict")
        case.assertEqual(record["route"], "resolving_conflict")
        case.assertEqual(
            record["task_ref"], f"{_TEST_SPEC.slug}#{CONFLICT_ISSUE}@{baseline}",
        )


if __name__ == "__main__":
    unittest.main()
