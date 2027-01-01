# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the branch carries, read in one pass from the per-issue checkout.

What that reading has to show before anything is pushed is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").

What the REMOTE's tip means is left to each owner that asks for one. Making
that tip askable at all is here all the same: what `_readable_remote_tip`
establishes is an object in THIS checkout's store.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.workflow.stages.discussion import (
    models as _models,
    run as _run,
    state as _state,
)


def _plan_artifact(run: _models._DiscussionRun) -> _models._PlanArtifact:
    """Read what the branch is carrying, in one pass.

    Every probe is taken, not just enough of them to reach a verdict, because
    the reading is also what the refusal quotes: an operator told only the
    first thing that was wrong would fix it and be refused again for the next.
    """
    branch = _naming._resolve_branch_name(
        run.state, run.spec, run.issue.number,
    )
    return _probe_plan_branch(run, branch, _plan_worktree(run, branch))


def _probe_plan_branch(
    run: _models._DiscussionRun, branch: str, worktree: Path,
) -> _models._PlanArtifact:
    """Take every probe the verdict and the refusal are both built from."""
    plan_path = _state._plan_path(run.issue.number)
    head_sha = _verification_probes._head_sha(worktree)
    base_sha = str(run.state.get(_state._BASE_SHA) or "")
    tree_status = _worktree_status._worktree_status(worktree)
    return _models._PlanArtifact(
        branch=branch,
        worktree=worktree,
        plan_path=plan_path,
        head_sha=head_sha,
        head_attached=_verification_probes._head_on_branch(worktree, branch),
        base_sha=base_sha,
        tree_readable=tree_status.readable,
        plan_in_head=_verification_probes._revision_contains_path(
            worktree, head_sha, plan_path,
        ),
        dirty_files=tree_status.paths,
        changed_paths=tuple(
            _verification_probes._committed_paths_since(
                worktree, base_sha, head_sha,
            ),
        ),
    )


def _plan_worktree(run: _models._DiscussionRun, branch: str) -> Path:
    """The checkout the artifact is read and pushed from, restored if gone.

    A checkout still on disk is taken exactly as it stands, once it is proven
    the issue's own (`creation._retained_checkout`), because
    `run._ensure_round_worktree` could force-remove it.
    """
    worktree = _worktree_creation._retained_checkout(run.spec, run.issue.number)
    if worktree is not None:
        return worktree
    return _run._ensure_round_worktree(run, branch)


def _readable_remote_tip(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    remote_tip: str,
) -> bool:
    """True when the remote's tip is readable here, fetching the branch once if it is not.

    False means nothing about that tip can be established here, whatever the
    fetch reported (`git/measurement/commits._base_object_present`).
    """
    if _verification_probes._commit_present(artifact.worktree, remote_tip):
        return True
    _branch_transport._authed_target_fetch(run.spec, artifact.branch)
    return _verification_probes._commit_present(artifact.worktree, remote_tip)
