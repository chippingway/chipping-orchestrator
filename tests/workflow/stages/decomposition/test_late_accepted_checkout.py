# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The checkout an accepted late verdict publishes from and hands on, over a real clone.

Admission proves the checkout the issue's own before the adjudication is
settled, but the pull request reads and the exemption come after it, and a
tree switched onto the flat branch at the accepted commit stands on that
commit cleanly. So the push takes the proof again and refuses with nothing
pushed or relabelled, and the retry finding a push a dead process made
already landed refuses the handoff by the same proof: it records the
receipt that push is owed, and leaves the label, the generation, and every
park where they were.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.git import push_questions
from orchestrator.git.worktrees import naming
from tests.git.worktrees.real_git_test_support import _run_git
from tests.workflow.stages.decomposition.late_accepted_support import (
    LABEL_DECOMPOSING,
    _AcceptedCheckoutCase,
)
from tests.workflow.stages.decomposition.late_test_support import LATE_ISSUE_NUMBER

_FLAT_BRANCH = f"orchestrator/issue-{LATE_ISSUE_NUMBER}"

# Who commits on the switched checkout: an operator, named explicitly so no
# ambient git identity is needed.
_OPERATOR = ("-c", "user.name=Operator", "-c", "user.email=operator@example.invalid")


def _preparing(worktree, sent: list):
    """A push transport preparing in `worktree`, switched to the flat branch meanwhile, asking last; its sends."""

    def wrapper(*_args, **_kwargs):
        _run_git("checkout", "-q", "-b", _FLAT_BRANCH, cwd=worktree)
        push_questions._asks()
        sent.append(True)
        return True
    return wrapper


class AcceptedCheckoutTest(_AcceptedCheckoutCase):
    """An accepted candidate can be published and handed back only from the issue's own checkout."""

    def setUp(self) -> None:
        super().setUp()
        self._read = self.gh.get_pr
        self._commits_on_switch = False

    def test_the_issue_s_own_checkout_is_published(self) -> None:
        issue = self._accepted()

        self._adjudicated(issue)

        self.assertEqual(self.push.call_count, 1)
        self.assertNotEqual(self.gh.workflow_label(issue), LABEL_DECOMPOSING)

    def test_a_switch_mid_read_pushes_nothing(self) -> None:
        # Switched while the pull request is read, or while the push transport
        # prepares in the worktree behind the last proof -- the push's own
        # question refusing it there before anything is sent: the label and
        # the generation stay on the adjudication.
        for transported in (False, True):
            with self.subTest(transported=transported):
                self.setUp()
                issue = self._accepted()
                read = self._read if transported else self._switched_read
                sent = []
                if transported:
                    self.push.side_effect = _preparing(self.repo.worktree, sent)
                with patch.object(self.gh, "get_pr", side_effect=read):
                    self.assertRaises(naming.BranchRefused, self._adjudicated, issue)

                self.assertEqual((self.push.call_count, sent), (int(transported), []))
                self.assertEqual(self.gh.workflow_label(issue), LABEL_DECOMPOSING)

    def test_a_landed_push_hands_nothing_on(self) -> None:
        # The retry finds the push a dead process made already landed, and the
        # tree is switched onto the flat branch while the pull request is read
        # -- at the accepted commit, or carrying a commit of its own, which the
        # standing proof behind would otherwise park as a moved checkout. Either
        # is refused as no checkout of the issue's own, with nothing parked.
        for commits in (False, True):
            with self.subTest(commits_on_switch=commits):
                self.setUp()
                issue = self._accepted()
                self.push.side_effect = RuntimeError("the process died inside the push")
                self.assertRaises(RuntimeError, self._adjudicated, issue)
                self.push.reset_mock(side_effect=True)
                self.pull_request.head.sha = self.repo.published
                self._commits_on_switch = commits

                with patch.object(self.gh, "get_pr", side_effect=self._switched_read):
                    self.assertRaises(naming.BranchRefused, self._adjudicated, issue)

                recorded = self.gh.pinned_data(LATE_ISSUE_NUMBER)
                self.assertEqual(self.push.call_count, 0)
                self.assertEqual(self.gh.workflow_label(issue), LABEL_DECOMPOSING)
                self.assertEqual(recorded.get("implementing_published_sha"), self.repo.published)
                self.assertEqual(recorded.get("late_cycle_id"), self.generation.cycle_id)
                self.assertIsNone(recorded.get("park_reason"))

    def _switched_read(self, number: int):
        """Read pull request `number`, switching the checkout onto the flat branch at its head the first time."""
        worktree = self.repo.worktree
        if not _run_git("branch", "--list", _FLAT_BRANCH, cwd=worktree).strip():
            _run_git("checkout", "-q", "-b", _FLAT_BRANCH, cwd=worktree)
            if self._commits_on_switch:
                _run_git(*_OPERATOR, "commit", "-q", "--allow-empty", "-m", "operator work", cwd=worktree)
        return self._read(number)


if __name__ == "__main__":
    unittest.main()
