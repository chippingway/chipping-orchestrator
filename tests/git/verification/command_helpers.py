# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Fixtures for running real verify commands against a real git worktree.

The dirty and HEAD probes read git state, so the classification paths can
only be exercised against a repository with a commit in it.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from orchestrator.agents import processes
from tests.support.git import run_git
from tests.workflow.fixtures import TEST_BASE_BRANCH

QUIET_FLAG = "-q"
GIT_CONFIG = "config"
SEED_FILE = "seed"


class RegisteredCommunicate:
    def __init__(self, process, seen):
        self.process = process
        self.seen = seen

    def __call__(self, *_args, **_kwargs):
        with processes._running_procs_lock:
            self.seen["during"] = self.process in processes._running_procs
        return "", ""


class VerifyCommandsFixtureMixin:
    def setUp(self) -> None:
        self.worktree = Path(tempfile.mkdtemp())
        worktree = self.worktree
        # Initialize a git repo so the dirty-detection branch works.
        run_git("init", QUIET_FLAG, "-b", TEST_BASE_BRANCH, cwd=worktree)
        run_git(GIT_CONFIG, "user.email", "t@t", cwd=worktree)
        run_git(GIT_CONFIG, "user.name", "t", cwd=worktree)
        (worktree / SEED_FILE).write_text("x")
        run_git("add", ".", cwd=worktree)
        run_git("commit", QUIET_FLAG, "-m", SEED_FILE, cwd=worktree)

    def tearDown(self) -> None:
        shutil.rmtree(self.worktree, ignore_errors=True)
