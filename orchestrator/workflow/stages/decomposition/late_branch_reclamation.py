# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reclaim only this issue's superseded branch and verify its local teardown.

The obligation remains failed until both the remote branch and local
checkout and branch are gone. Only the issue's exact current-layout branch is
owned, and only where no other configured repository derives it too; any other
recorded name, the flat `orchestrator/issue-<n>` included, is never deleted,
and the checkout is removed only where it is proven the issue's own. The
rules are in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("What a cleared split actually does").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import (
    attribution as _attribution,
    cleanup as _worktree_cleanup,
    naming as _naming,
    paths as _worktree_paths,
)
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.late_split.obligations import LateResourceState
from orchestrator.workflow.stages.decomposition import (
    late_cleanup_state as _late_cleanup_state,
)

log = logging.getLogger("orchestrator.workflow")



def _ours(
    spec: _config_models.RepoSpec, issue_number: int, branch: str,
) -> bool:
    """Whether a recorded target is THIS issue's own branch.

    An exact match against the one name the current layout derives for this
    spec and issue, and only where no other configured repository claims it.
    """
    if not isinstance(branch, str) or branch != _naming._branch_name(spec, issue_number):
        return False
    return _attribution._sole_claimant(spec, issue_number, config.default_repo_specs())


def _reclaim_branch(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue_number: int,
    generation: LateGeneration,
    branch: str,
) -> LateGeneration:
    """Take down every surface this branch exists on, and record the answer.

    The two halves are attempted independently, and the entry is what BOTH
    said; a target that is not this issue's own attempts neither.

    Recorded whichever way it went: a `failed` obligation is still an
    obligation, and writing it is what keeps the retry pointed at the same
    branch rather than at whatever the resolver would name later.
    """
    if not _ours(spec, issue_number, branch):
        log.error(
            "issue=#%d recorded branch %r is not the branch this issue alone "
            "is published under; refusing to delete it", issue_number, branch,
        )
        return _late_cleanup_state._recorded(generation, _late_cleanup_state._BRANCH, branch, LateResourceState.FAILED)
    try:
        deleted = gh.delete_remote_branch(branch)
    except Exception:
        log.exception("superseded branch %r delete raised", branch)
        deleted = False
    local_gone = _local_gone(spec, issue_number, branch)
    return _late_cleanup_state._recorded(generation, _late_cleanup_state._BRANCH, branch, (
        LateResourceState.RECONCILED if deleted and local_gone
        else LateResourceState.FAILED
    ))


def _local_gone(
    spec: _config_models.RepoSpec, issue_number: int, branch: str,
) -> bool:
    """Take the local checkout and ref down, and say whether they are gone."""
    _worktree_cleanup._remove_issue_worktree(spec, issue_number)
    _worktree_cleanup._delete_local_issue_branch(spec, issue_number, branch)
    if _worktree_paths._worktree_path(spec, issue_number).exists():
        log.warning(
            "issue=#%d worktree is still on disk after the teardown; the "
            "branch obligation stays owed", issue_number,
        )
        return False
    if _worktree_cleanup._local_branch_present(spec, branch):
        log.warning(
            "issue=#%d local branch %r survived the teardown; the branch "
            "obligation stays owed", issue_number, branch,
        )
        return False
    return True
