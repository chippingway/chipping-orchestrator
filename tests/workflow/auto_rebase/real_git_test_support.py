# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from orchestrator import config
from orchestrator.git import branch_transport
from orchestrator.workflow.engine import base_refresh
from tests.support.git import run_git
from tests.support.git_sandbox import LocalTransport, seeded_remote
from tests.workflow.auto_rebase.gate_reads_support import _gate_base_reads, _remote_on_disk

# The label and pull-request state this tree spells for itself, beside
# the fixture literals every other base-sync case reads them from.
from tests.workflow.auto_rebase.refresh_test_support import (
    LABEL_IMPLEMENTING,
    STATE_OPEN,
    FakeGitHubClient,
    FakePR,
    make_issue,
)

REPO_SLUG = "acme/widget"
BASE_BRANCH = "main"
PR_BRANCH = "orchestrator/acme__widget/issue-7"
KEY_CONFLICT_ROUND = "conflict_round"
KEY_REVIEW_ROUND = "review_round"
ADD_COMMAND = "add"
PUSH_COMMAND = "push"
ORIGIN_REMOTE = "origin"
WORKTREES_DIR_NAME = "worktrees"
WORKTREES_DIR_ATTR = "WORKTREES_DIR"
EXTRA_FILENAME = "extra.txt"
PR_NUMBER = 42


def _branch(issue_number: int) -> str:
    return f"orchestrator/acme__widget/issue-{issue_number}"


class _FixtureBuilder:
    def __init__(self, fixture) -> None:
        self._fixture = fixture

    def prepare(self) -> None:
        fixture = self._fixture
        remote, work = seeded_remote(fixture._tmpdir)
        fixture._remote = remote
        fixture._work = work
        self._initialize_worktree()
        self._configure_runtime()

    def _initialize_worktree(self) -> None:
        fixture = self._fixture
        fixture._wt_root = fixture._tmpdir / WORKTREES_DIR_NAME / "acme__widget"
        fixture._wt_root.mkdir(parents=True)
        fixture._wt = fixture._wt_root / "issue-7"
        run_git(
            "worktree",
            ADD_COMMAND,
            "-b",
            PR_BRANCH,
            str(fixture._wt),
            "origin/main",
            cwd=fixture._work,
        )
        (fixture._wt / "feature.py").write_text("feature\n")
        run_git(ADD_COMMAND, ".", cwd=fixture._wt)
        run_git("commit", "-m", "feat: add feature", cwd=fixture._wt)

    def _configure_runtime(self) -> None:
        fixture = self._fixture
        fixture._spec = config.RepoSpec(
            slug=REPO_SLUG,
            target_root=fixture._work,
            base_branch=BASE_BRANCH,
        )
        fixture._gh = FakeGitHubClient()
        fixture._gh.add_issue(make_issue(7, label=LABEL_IMPLEMENTING))
        # The rebased head is measured before it is pushed, and the base that
        # measurement freezes is answered rather than read, so the test stays
        # about the git side of the refresh; the branch reading the candidate
        # is published on goes to the bare remote below.
        _gate_base_reads(fixture)
        fixture._transport = LocalTransport()
        fixture._fetch_patch = patch.object(
            branch_transport,
            "_authed_target_fetch",
            side_effect=fixture._transport.fetch,
        )
        fixture._fetch_patch.start()
        fixture.addCleanup(fixture._fetch_patch.stop)
        _remote_on_disk(fixture, REPO_SLUG, fixture._remote)


class _RefreshBaseRealGitFixture:
    """Integration coverage for `_refresh_base_and_worktrees` against a real
    bare remote + per-issue worktree. Mirrors `SquashHelperRealGitTest`'s
    setup so the helper's interaction with `git fetch` / `git rebase` /
    `git rebase --abort` is exercised end-to-end.
    """

    def setUp(self) -> None:
        self._tmpdir = Path(tempfile.mkdtemp(prefix="orch-refresh-real-"))
        self.addCleanup(
            shutil.rmtree,
            str(self._tmpdir),
            ignore_errors=True,
        )
        _FixtureBuilder(self).prepare()

    def _seed_pr_state(
        self,
        issue_number: int,
        pr_number: int = 999,
        *,
        merged: bool = False,
        state: str = STATE_OPEN,
    ) -> None:
        self._gh.seed_state(
            issue_number,
            pr_number=pr_number,
            branch=_branch(issue_number),
        )
        self._gh.add_pr(
            FakePR(
                number=pr_number,
                head_branch=_branch(issue_number),
                merged=merged,
                state=state,
            )
        )

    def _advance_base(self, *, conflicting: bool) -> None:
        """Push a new commit to origin/main. When `conflicting=True`, the
        commit edits `feature.py` so a base rebase of the per-issue branch
        will conflict with the local feature commit.
        """
        run_git("checkout", BASE_BRANCH, cwd=self._work)
        filename = "feature.py" if conflicting else EXTRA_FILENAME
        path = self._work / filename
        path.write_text("base side\n")
        run_git(ADD_COMMAND, ".", cwd=self._work)
        run_git("commit", "-m", "base advance", cwd=self._work)
        run_git(PUSH_COMMAND, ORIGIN_REMOTE, BASE_BRANCH, cwd=self._work)

    def _wt_head(self) -> str:
        return run_git("rev-parse", "HEAD", cwd=self._wt).strip()

    def _is_clean(self) -> bool:
        return run_git("status", "--porcelain", cwd=self._wt).strip() == ""

    def _refresh(self) -> None:
        with patch.object(
            config,
            WORKTREES_DIR_ATTR,
            self._tmpdir / WORKTREES_DIR_NAME,
        ):
            base_refresh._refresh_base_and_worktrees(self._gh, self._spec)
