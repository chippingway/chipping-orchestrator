# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The worktree a conflict tick works in, and the probes that license force-publishing over a stale PR head.

Both probes fail closed: an unreadable fetch, an unparsable count, or an
unrecognized head answers "no". What each reading decides is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport as _branch_transport, commit_counts as _commit_counts
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.conflicts import models as _models


def _ensure_conflict_worktree(ctx: _models._ConflictContext) -> Path:
    """The issue's own checkout, or one `_ensure_pr_worktree` restores where none stands.

    The branch is resolved first, so a record naming no branch live work may
    use is refused whether or not the checkout is still on disk. A checkout
    still standing may be mid-rebase of exactly that branch; one not proven the
    issue's own raises `naming.BranchRefused`.
    """
    branch = _naming._resolve_branch_name(ctx.state, ctx.spec, ctx.issue.number)
    return _worktree_creation._retained_checkout(
        ctx.spec, ctx.issue.number, rebasing=True,
    ) or _worktree_creation._ensure_pr_worktree(ctx.spec, ctx.issue.number, branch=branch)


def _pr_head_orchestrator_produced(state: PinnedState, pr) -> bool:
    """True when the remote PR head is a SHA the orchestrator itself recorded.

    Only the head pinned as `docs_checked_sha` counts: any other may carry a
    commit pushed directly to the PR branch.
    """
    head = getattr(getattr(pr, "head", None), "sha", None) or ""
    return bool(head) and head == state.get("docs_checked_sha")


def _already_rebased_onto_base(spec: _config_models.RepoSpec, wt: Path) -> bool:
    """True when the worktree HEAD already sits on top of `<remote>/<base>`.

    Re-fetches base first, since the stage's own base fetch comes later, and
    checks that no base commit is missing from HEAD.

    Fails closed on fetch failure: a stale `<remote>/<base>` ref would
    let `rev-list HEAD..<remote>/<base>` report "no missing commits"
    purely because the local mirror predates the real base tip.
    """
    fetch = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{spec.base_branch}:"
        f"refs/remotes/{spec.remote_name}/{spec.base_branch}",
        cwd=wt,
    )
    if fetch.returncode != 0:
        return False
    return _commit_counts._commit_count(wt, f"HEAD..{spec.remote_name}/{spec.base_branch}") == 0
