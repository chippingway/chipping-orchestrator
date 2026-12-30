# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Rebasing one issue worktree onto its base, and the pre-PR path that runs it.

Every command here goes through the hardened git envelope, since the worktree is
agent-writable (`docs/architecture.md#hardened-local-git-gitcommands_git_hardened`).

Importing this owner loads no PyGithub type, so the caller hands in the
question asked ahead of an abort -- whose checkout this still is -- rather than
this owner importing the one that answers it.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands as _commands
from orchestrator.git.base_sync import state as _state
from orchestrator.git.verification import status as _worktree_status

log = _state.log


def _rebase_base_into_worktree(
    spec: _config_models.RepoSpec, worktree: Path
) -> tuple[bool, list[str]]:
    """Run `git rebase <remote>/<base>` in the worktree.

    Returns `(succeeded, conflicted_files)`. On success, `conflicted_files`
    is empty -- whether the rebase was a no-op or replayed commits is the
    caller's job to detect via the HEAD-SHA delta. On failure, the
    conflicted-file list is the unmerged paths from
    `git diff --name-only --diff-filter=U`; an empty list reads as a rebase
    that failed for a non-conflict reason (hooks, permissions, etc.).
    """
    rebase_result = _commands._git_hardened(
        "rebase",
        f"{spec.remote_name}/{spec.base_branch}", cwd=worktree,
    )
    if rebase_result.returncode == 0:
        return True, []
    conflicted = _commands._git_hardened(
        "diff", "--name-only", "--diff-filter=U", cwd=worktree,
    )
    files = [
        line.strip() for line in (conflicted.stdout or "").splitlines()
        if line.strip()
    ]
    return False, files


def _rebase_state_exists(worktree: Path, state_dir: str) -> bool:
    """Whether one git rebase-state path exists; False where git names no such path."""
    git_path_result = _commands._git_hardened(
        "rev-parse", "--git-path", state_dir, cwd=worktree,
    )
    if git_path_result.returncode != 0:
        return False
    path = (git_path_result.stdout or "").strip()
    if not path:
        return False
    state_path = Path(path)
    if not state_path.is_absolute():
        state_path = worktree / state_path
    return state_path.exists()


def _rebase_in_progress(worktree: Path) -> bool:
    """Return True when the worktree still has an unfinished rebase."""
    return any(
        _rebase_state_exists(worktree, state_dir)
        for state_dir in ("rebase-merge", "rebase-apply")
    )


def _holds_uncommitted_work(worktree: Path, issue_number: int) -> bool:
    """Whether `_worktree_dirty_files` names any path in the worktree, which holds a pre-PR rebase off."""
    if not _worktree_status._worktree_dirty_files(worktree):
        return False
    log.debug("issue=#%d skipping base sync: worktree has uncommitted changes", issue_number)
    return True


def _sync_pre_pr_worktree(
    spec: _config_models.RepoSpec,
    worktree: Path,
    issue_number: int,
    behind: int,
    *,
    ahead_of_the_abort: Callable[[], bool],
) -> None:
    """Try to rebase one pre-PR worktree, and ask git to abort a rebase that fails.

    Which worktrees are routed here is in `docs/state-machine.md#base-refresh`
    ("Base refresh"). A conflict is left unresolved, with no relabel. An
    abort that fails is logged, and nothing
    else is done about the tree it leaves.

    `ahead_of_the_abort` is asked before that abort, and a False answer leaves the
    worktree exactly as the rebase left it. It is required, so no caller can leave
    the question out.
    """
    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    succeeded, conflicted_files = _rebase_base_into_worktree(spec, worktree)
    if succeeded:
        log.info(
            "issue=#%d rebased worktree onto %s (was %d commit(s) behind)",
            issue_number,
            base_ref,
            behind,
        )
        return
    if not ahead_of_the_abort():
        return

    abort_result = _commands._git_hardened("rebase", "--abort", cwd=worktree)
    if abort_result.returncode != 0:
        log.warning(
            "issue=#%d base rebase failed and abort failed: %s",
            issue_number,
            (abort_result.stderr or "").strip(),
        )
    if conflicted_files:
        log.info(
            "issue=#%d base rebase has %d conflict(s); aborted -- "
            "resolving_conflict will handle it once a PR exists",
            issue_number,
            len(conflicted_files),
        )
        return
    log.warning(
        "issue=#%d base rebase failed without conflicted files; aborted",
        issue_number,
    )
