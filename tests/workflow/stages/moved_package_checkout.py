# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A real repository whose branch moved a package larger than the default ceiling.

The shape a move has in practice: the base carries a package with more lines
than one pull request may add, the branch's first commit lands all of it on new
paths with one import of each module rewritten, and its second adds a module of
the size a case asks for. Counted where its files land the branch is past the
ceiling whatever the second commit holds; counted by its edits, it adds exactly
what the case sized it at.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from tests.support.git import run_git

_MODULES = tuple(f"module_{number}.py" for number in range(5))

_MODULE_LINES = 1000

_OLD_PACKAGE = "pkg/old"

_NEW_PACKAGE = "pkg/new"

_NEW_MODULE = f"{_NEW_PACKAGE}/added.py"


def _lines(label: str, count: int) -> str:
    """Distinct lines, so what a diff reports added is exactly what was written."""
    return "".join(f"{label} line {number}\n" for number in range(count))


class MovedPackageCheckout:
    """The base, the commit that moved the package, and the one that grew it."""

    def __init__(self, added_lines: int) -> None:
        """Size the branch's second commit so the whole branch adds `added_lines`."""
        self._root = tempfile.TemporaryDirectory(prefix="orch-moved-package-")
        self.worktree = Path(self._root.name) / "checkout"
        self.base = ""
        self.moved = ""
        self.candidate = ""
        self._grown_by = added_lines - len(_MODULES)

    def prepare(self, test_case) -> None:
        """Raise the three commits, and hand teardown to the test case."""
        test_case.addCleanup(self._root.cleanup)
        self.worktree.mkdir(parents=True)
        run_git("init", "--quiet", "-b", "main", cwd=self.worktree)
        self.base = self._with_the_package_at(_OLD_PACKAGE)
        run_git("rm", "-r", "--quiet", _OLD_PACKAGE, cwd=self.worktree)
        self.moved = self._with_the_package_at(_NEW_PACKAGE)
        (self.worktree / _NEW_MODULE).write_text(_lines("added", self._grown_by))
        self.candidate = self._commit("grow the package")

    def _with_the_package_at(self, package: str) -> str:
        """Commit the package at this path, each module importing its sibling there."""
        landed = self.worktree / package
        landed.mkdir(parents=True)
        for module in _MODULES:
            importing = f"from {package} import sibling\n"
            (landed / module).write_text(importing + _lines(module, _MODULE_LINES))
        return self._commit(f"the package at {package}")

    def _commit(self, message: str) -> str:
        run_git("add", "-A", cwd=self.worktree)
        run_git("commit", "--quiet", "-m", message, cwd=self.worktree)
        return run_git("rev-parse", "HEAD", cwd=self.worktree).strip()
