# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Decomposer worktree lifecycle: path, fresh creation, and removal.

Creation reuses no earlier checkout. Whether a kept one is worked in again is
the caller's to decide.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, commands, locks
from orchestrator.git.worktrees import paths

log = logging.getLogger("orchestrator.worktree_lifecycle")


def _decompose_worktree_path(spec: _config_models.RepoSpec, issue_number: int) -> Path:
    return paths._repo_worktrees_root(spec) / f"decompose-{issue_number}"


def _ensure_decompose_worktree(spec: _config_models.RepoSpec, issue_number: int) -> Path:
    """Create the decomposer's worktree fresh from `<remote>/<base>`, a short name as in `creation`.

    A forced removal of any existing decomposer worktree is attempted first. Its
    result is not checked, and neither is the fetch's: a failed fetch leaves the base
    as this clone last saw it. A creation git refuses raises `RuntimeError`.
    """
    with locks._target_root_lock(spec.target_root):
        paths._repo_worktrees_root(spec).mkdir(parents=True, exist_ok=True)
        wt = _decompose_worktree_path(spec, issue_number)
        if wt.exists():
            commands._git(
                "worktree", "remove", "--force", str(wt),
                cwd=spec.target_root,
            )
        branch_transport._authed_target_fetch(spec, spec.base_branch)
        worktree_result = commands._git(
            "worktree", "add", "--detach", str(wt),
            f"{spec.remote_name}/{spec.base_branch}",
            cwd=spec.target_root,
        )
        if worktree_result.returncode != 0:
            raise RuntimeError(
                f"git worktree add failed: {worktree_result.stderr}"
            )
        return wt


def _run_decompose_worktree_removal(spec: _config_models.RepoSpec, issue_number: int) -> None:
    """Attempt a forced removal of any decomposer worktree under the parent lock; git's answer is not read."""
    wt = _decompose_worktree_path(spec, issue_number)
    if wt.exists():
        with locks._target_root_lock(spec.target_root):
            commands._git(
                "worktree", "remove", "--force", str(wt),
                cwd=spec.target_root,
            )


def _cleanup_decompose_worktree(spec: _config_models.RepoSpec, issue_number: int) -> None:
    """Attempt to remove the decomposer's worktree if it exists.

    Every step -- including path resolution -- rides the best-effort guard, so
    an exception is logged rather than raised and cannot mask the real exit. A
    removal git refuses is not reported.
    """
    try:
        _run_decompose_worktree_removal(spec, issue_number)
    except Exception:
        log.exception(
            "issue=#%d failed to clean up decomposer worktree", issue_number,
        )
