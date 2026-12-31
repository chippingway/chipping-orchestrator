# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The rebase itself, and what has to precede it.

Both fetches go through the hardened authenticated path rather than a plain
`git fetch`, and both park on failure instead of proceeding: rebasing onto a
stale `<remote>/<base>` could produce a branch that is already behind the
moment it lands.

`merge_attempt` is offered for every rebase that ran, including the failures, for the operator
reading why a pull request keeps coming back here. What each outcome leads to is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.base_sync import pre_pr as _base_sync_pre_pr
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.conflicts import (
    evidence as _evidence,
    models as _models,
    parks as _conflict_parks,
    publication as _publication,
    replay_records as _replay_records,
    resume_reports as _resume_reports,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


def _fetch_pr_branch(
    ctx: _models._ConflictContext, wt: Path, branch: str,
) -> bool:
    """Fetch `<remote>/<branch>` into the worktree. Returns False (after
    parking) on fetch failure, True otherwise."""
    spec = ctx.spec
    fetch_branch = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{branch}:refs/remotes/{spec.remote_name}/{branch}",
        cwd=wt,
    )
    if fetch_branch.returncode == 0:
        return True
    log.error(
        "issue=#%d branch fetch failed in resolving_conflict: %s",
        ctx.issue.number, (fetch_branch.stderr or "").strip(),
    )
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} `git fetch {spec.remote_name} {branch}` "
        "failed during conflict resolution; see orchestrator logs.",
        reason=_state._REASON_FETCH_FAILED,
        once=True,
    )
    return False


def _fetch_base_ref(ctx: _models._ConflictContext, wt: Path) -> bool:
    """Fetch `<remote>/<base>` into the worktree. Returns False (after
    parking) on fetch failure, True otherwise."""
    spec = ctx.spec
    fetch_base = _branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{spec.base_branch}:"
        f"refs/remotes/{spec.remote_name}/{spec.base_branch}",
        cwd=wt,
    )
    if fetch_base.returncode == 0:
        return True
    log.error(
        "issue=#%d base fetch failed in resolving_conflict: %s",
        ctx.issue.number, (fetch_base.stderr or "").strip(),
    )
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} "
        f"`git fetch {spec.remote_name} {spec.base_branch}` "
        "failed during conflict resolution; see orchestrator logs.",
        reason=_state._REASON_FETCH_FAILED,
        once=True,
    )
    return False


def _settles_the_saved_report(
    ctx: _models._ConflictContext, sync: _models._WorktreeSync,
) -> bool:
    """Settle a saved report of the head the pull request carries, behind the edit.

    True where it holds the tick.

    Only over a checkout not ahead of its remote: one ahead of it carries
    commits the recovered push publishes under its own guards, and the report
    of those waits for that push.
    """
    return not sync.ahead and _resume_reports._holds_the_saved_report(ctx)


def _capped(ctx: _models._ConflictContext, conflict_round: int) -> bool:
    """Park a branch that has spent every round `MAX_CONFLICT_ROUNDS` allows it; True where it parked."""
    if conflict_round < config.MAX_CONFLICT_ROUNDS:
        return False
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} auto-conflict-resolution still failing "
        f"after {conflict_round} round(s) "
        f"(`MAX_CONFLICT_ROUNDS={config.MAX_CONFLICT_ROUNDS}`); manual "
        "intervention needed.",
        reason="conflict_cap",
    )
    return True


def _rebase_and_dispose(
    ctx: _models._ConflictContext, pr_number, conflict_round: int, wt: Path,
) -> None:
    """Rebase the worktree onto base, emit `merge_attempt`, and dispose.

    A head nothing could read parks with nothing rebased, and a fork point that
    would not read costs the evidence and nothing else.

    A report this issue recorded and has not settled is settled first, ahead of
    the cap, and while it cannot be nothing is rebased.

    The checkout is proven the issue's own again last before the rebase; one that
    is not raises `naming.BranchRefused` with its branch unreplayed.
    """
    if _resume_reports._holds_the_rewrite(ctx) or _capped(ctx, conflict_round):
        return
    spec = ctx.spec
    before_sha = _verification_probes._head_sha(wt)
    if not before_sha:
        _conflict_parks._park_unreadable_head(ctx)
        return
    replayed = _evidence._replayed(spec, wt, before_sha)
    _replay_records._records_the_replay(ctx, replayed, pr_number)
    _worktree_creation._proven_checkout(spec, ctx.issue.number, wt, rebasing=True)
    succeeded, conflicted_files = _base_sync_pre_pr._rebase_base_into_worktree(
        spec, wt,
    )
    ctx.gh.emit_event(
        "merge_attempt",
        issue_number=ctx.issue.number,
        stage="resolving_conflict",
        pr_number=int(pr_number),
        sha=before_sha or None,
        method="base_rebase",
        result=_merge_result(succeeded, conflicted_files),
        conflict_round=conflict_round,
        review_round=int(ctx.state.get(_pinned_keys.REVIEW_ROUND) or 0),
        retry_count=ctx.state.get(_pinned_keys.RETRY_COUNT),
    )

    if succeeded:
        _publication._publish_clean_rebase(
            ctx, wt, replayed, conflict_round, pr_number,
        )
        return

    if not conflicted_files:
        _conflict_parks._park_conflict(
            ctx,
            f"{config.HITL_MENTIONS} "
            f"`git rebase {spec.remote_name}/{spec.base_branch}` "
            "failed without listing conflicted files; manual intervention "
            "needed.",
            reason="rebase_failed_no_files",
        )
        return

    _publication._resolve_conflicts_with_agent(
        ctx, conflicted_files, before_sha, conflict_round,
    )


def _merge_result(succeeded: bool, conflicted_files) -> str:
    """Map a base-rebase outcome to the `merge_attempt` event's `result`."""
    if succeeded:
        return "success"
    return "conflict" if conflicted_files else "failed"
