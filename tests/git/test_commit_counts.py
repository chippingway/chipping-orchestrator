# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The shared commit count, and the git owners that decide what an unread one means."""

from __future__ import annotations

import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from orchestrator.git import commands, commit_counts
from orchestrator.git.publication import planning, resume
from orchestrator.git.worktrees import creation, recovery
from tests.support.diverged_history import AHEAD, BASE_REF, BRANCH, DivergedHistoryCase

CHECKOUT = Path("/tmp/orchestrator-test-commit-counts")
COMMIT_RANGE = f"{BASE_REF}..HEAD"
# A base no fetch ever wrote, so a count against it is a walk git refuses.
UNREAD_REMOTE = "never-fetched"
UNREAD_REF = f"{UNREAD_REMOTE}/main"
GIT_FAILURE_EXIT_CODE = 128
# What git exits with and prints, and the count that is.
ANSWERS = (
    (0, "3\n", 3),
    (0, "0\n", 0),
    (0, "", 0),
    (0, "not a number\n", None),
    (GIT_FAILURE_EXIT_CODE, "", None),
)


class CommitCountTest(unittest.TestCase):
    """What the read makes of each answer git can give it."""

    def test_only_a_number_is_a_count(self) -> None:
        # A walk that failed and one that printed no number are unread, and
        # neither may pass for the range that holds nothing.
        for returncode, stdout, expected in ANSWERS:
            answered = subprocess.CompletedProcess(("git",), returncode, stdout, "")
            with (
                self.subTest(returncode=returncode, stdout=stdout),
                patch.object(commands, "_git_hardened", return_value=answered) as hardened,
            ):
                self.assertEqual(commit_counts._commit_count(CHECKOUT, COMMIT_RANGE), expected)
                hardened.assert_called_once_with("rev-list", "--count", COMMIT_RANGE, cwd=CHECKOUT)

    def test_a_caller_can_have_malformed_output_raise(self) -> None:
        # Told apart from a walk that failed, which stays unread.
        malformed = subprocess.CompletedProcess(("git",), 0, "not a number\n", "")
        failed = subprocess.CompletedProcess(("git",), GIT_FAILURE_EXIT_CODE, "", "")
        with patch.object(commands, "_git_hardened", side_effect=(malformed, failed)):
            with self.assertRaises(ValueError):
                commit_counts._commit_count(CHECKOUT, COMMIT_RANGE, raises_malformed=True)
            self.assertIsNone(commit_counts._commit_count(CHECKOUT, COMMIT_RANGE, raises_malformed=True))


class WorkAheadTest(DivergedHistoryCase):
    """The counts of what a branch carries over its base, against real history."""

    def test_a_plant_hides_no_work(self) -> None:
        self.assert_plants_move_nothing(COMMIT_RANGE, self._counts, (AHEAD, True, AHEAD))

    def test_each_owner_keeps_its_unread_answer(self) -> None:
        unread = replace(self.spec, remote_name=UNREAD_REMOTE)
        self.assertEqual(recovery._branch_commit_count(unread, BRANCH, UNREAD_REF), 0)
        self.assertIs(creation._has_new_commits(unread, self.checkout), False)
        self.assertIsNone(creation._has_new_commits(unread, self.checkout, unread=None))
        with self.assertRaisesRegex(planning._SquashPreparationError, "rev-list failed: fatal"):
            planning._squash_commit_count(self.checkout, UNREAD_REF)

    def test_an_unread_count_proves_no_record(self) -> None:
        recorded = SimpleNamespace(head=self.head, base_sha=self.fork, count=AHEAD)
        self.assertEqual(resume._unprovable_claim(self.checkout, recorded), "")
        with patch.object(commit_counts, "_commit_count", return_value=None):
            self.assertIn("walks None", resume._unprovable_claim(self.checkout, recorded))

    def _counts(self) -> tuple:
        """What each owner says the branch carries over its base."""
        return (
            recovery._branch_commit_count(self.spec, BRANCH, BASE_REF),
            creation._has_new_commits(self.spec, self.checkout),
            planning._squash_commit_count(self.checkout, self.base),
        )
