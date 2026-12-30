# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a local issue branch carries past base, and the commit it points at.

Every probe here inspects the parent clone rather than a per-issue
worktree, so a caller can ask what a branch carries even when the worktree
it belongs to is gone.
"""
from __future__ import annotations

from orchestrator.config import models as _config_models
from orchestrator.git import commands, commit_counts, locks
from orchestrator.git.worktrees import naming as _naming


def _branch_has_unpushed_commits(
    spec: _config_models.RepoSpec, issue_number: int,
) -> str | None:
    """Return the issue's branch when it carries commits past base, or None.

    Whether those commits were pushed is not asked. The branch is the
    current-layout `_branch_name(spec, issue_number)` and nothing else.

    Returns None when:

    * the branch does not exist (no state to inspect);
    * it carries nothing past `<remote>/<base>`;
    * the count did not return (`_branch_commit_count`).
    """
    branch = _naming._branch_name(spec, issue_number)
    base_ref = f"refs/remotes/{spec.remote_name}/{spec.base_branch}"
    with locks._target_root_lock(spec.target_root):
        if _branch_commit_count(spec, branch, base_ref) > 0:
            return branch
    return None


def _branch_tip_sha(spec: _config_models.RepoSpec, branch: str) -> str:
    """Return the SHA one named local branch points at, or '' if it has none.

    The absolute-SHA counterpart to `_branch_has_unpushed_commits`: that probe
    answers "is this branch ahead of base", which cannot tell a commit made
    since some moment from commits the branch already carried.

    The branch is named by the caller rather than derived, because the caller
    is the one that knows which ref its recorded SHA belongs to. A read git
    answers with a non-zero exit is '' too.
    """
    with locks._target_root_lock(spec.target_root):
        tip_result = commands._git(
            "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}",
            cwd=spec.target_root,
        )
    if tip_result.returncode != 0:
        return ""
    return (tip_result.stdout or "").strip()


def _branch_commit_count(
    spec: _config_models.RepoSpec, branch: str, base_ref: str,
) -> int:
    """How many commits a local branch holds past `base_ref`, or zero where git gives no count."""
    local_ref = f"refs/heads/{branch}"
    have_local = commands._git(
        "rev-parse", "--verify", "--quiet", local_ref,
        cwd=spec.target_root,
    ).returncode == 0
    if not have_local:
        return 0
    return commit_counts._commit_count(spec.target_root, f"{base_ref}..{local_ref}") or 0
