# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""An issue branch and its base standing apart, and the plants that hide the distance from a plain walk."""

from __future__ import annotations

import contextlib
import tempfile
import unittest
from pathlib import Path

from orchestrator.git import commands
from tests.support.git import _seed_target_root, _spec_for, run_git

BASE_REF = "origin/main"
ISSUE = 7
BRANCH = "orchestrator/orch__realgit/issue-7"
# How far the two histories stand apart, each its own number so a count taken
# the wrong way round answers the other one.
AHEAD = 3
BEHIND = 2


@contextlib.contextmanager
def _replacement_ref(checkout: Path, commit: str, parent: str):
    """A stand-in for `commit` made on `parent`, served under its object id by `refs/replace/`."""
    run_git("replace", "--graft", commit, parent, cwd=checkout)
    try:
        yield
    finally:
        run_git("replace", "-d", commit, cwd=checkout)


@contextlib.contextmanager
def _graft_file(checkout: Path, commit: str, parent: str):
    """A graft naming `parent` as the parent of `commit`."""
    grafts = checkout / ".git" / "info" / "grafts"
    grafts.parent.mkdir(exist_ok=True)
    grafts.write_text(f"{commit} {parent}\n")
    try:
        yield
    finally:
        grafts.unlink()


class DivergedHistoryCase(unittest.TestCase):
    """A checkout on an issue branch `AHEAD` commits past the fork, its fetched base `BEHIND` past it."""

    def setUp(self) -> None:
        root = self.enterContext(tempfile.TemporaryDirectory(prefix="orch-diverged-history-"))
        checkout, fork = _seed_target_root(Path(root))
        self.checkout = checkout
        self.fork = fork
        self.spec = _spec_for(checkout)
        self.base = self._commits(BEHIND, "base")
        run_git("update-ref", f"refs/remotes/{BASE_REF}", self.base, cwd=checkout)
        run_git("checkout", "-q", "-b", BRANCH, fork, cwd=checkout)
        self.head = self._commits(AHEAD, "work")

    def assert_plants_move_nothing(self, commit_range: str, reads, expected: tuple) -> None:
        """`reads` answers `expected` though a plant leaves a plain walk of `commit_range` nothing to count.

        Each plant gives the tip the range excludes the tip it includes as a
        parent. The plain walk is taken beside the reads, so what they answer
        is the hardened envelope refusing a plant git honors.
        """
        tips = [self._tip(end) for end in commit_range.split("..")]
        for plant in (_replacement_ref, _graft_file):
            with self.subTest(plant=plant.__name__), plant(self.checkout, *tips):
                walked = commands._git("rev-list", "--count", commit_range, cwd=self.checkout)
                self.assertEqual(walked.stdout.strip(), "0")
                self.assertEqual(reads(), expected)

    def _commits(self, count: int, named: str) -> str:
        """Commit `count` times on the branch checked out, and return its tip."""
        for number in range(count):
            message = f"{named} {number}"
            run_git("commit", "--allow-empty", "-q", "-m", message, cwd=self.checkout)
        return self._tip("HEAD")

    def _tip(self, revision: str) -> str:
        """The commit `revision` names in the checkout."""
        return run_git("rev-parse", revision, cwd=self.checkout).strip()
