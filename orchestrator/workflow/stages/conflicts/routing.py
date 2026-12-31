# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One reading of the branch, and everything decided behind it.

What this stage publishes from and hands on is the checkout, so the tick begins
by restoring the worktree, re-fetching the PR branch's remote tip, and
comparing the two, and the dev resumes run behind that reading too.

The order past it is a settled round, the divergence guard, a body edit, a saved
report, a human reply, the recovered push, and only then the rebase, the one step
the `MAX_CONFLICT_ROUNDS` cap stands in front of. Why each comes where it does is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.git.publication import probes as _publication_probes
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import drift as _drift
from orchestrator.workflow.stages.conflicts import (
    divergence as _divergence,
    guards as _guards,
    models as _models,
    parks as _conflict_parks,
    rebase as _rebase,
    resume as _resume,
    state as _state,
    transitions as _transitions,
)

log = logging.getLogger("orchestrator.workflow")


def _drive_conflict_rebase(
    ctx: _models._ConflictContext, pr, pr_number,
) -> None:
    """Prepare the worktree, reconcile what it carries, and rebase; the cap is the rebase owner's to ask."""
    conflict_round = int(ctx.state.get(_pinned_keys.CONFLICT_ROUND) or 0)
    wt = _prepare_conflict_worktree(ctx, pr, pr_number, conflict_round)
    if wt is None:
        return
    _rebase._rebase_and_dispose(ctx, pr_number, conflict_round, wt)


def _prepare_conflict_worktree(
    ctx: _models._ConflictContext, pr, pr_number, conflict_round: int,
) -> Path | None:
    """Restore the worktree, refresh remote refs, and reconcile a diverged or
    crash-recovered branch before the base rebase.

    Returns the worktree to rebase, or ``None`` when the tick is fully handled.
    """
    wt = _guards._ensure_conflict_worktree(ctx)
    branch = _naming._resolve_branch_name(
        ctx.state, ctx.spec, ctx.issue.number,
    )

    if not _rebase._fetch_pr_branch(ctx, wt, branch):
        return None

    # One reading: a recovered push with no lease from the divergence guard is
    # pinned to the tip these counts are about.
    divergence = _publication_probes._branch_divergence(ctx.spec, wt, branch)
    if not divergence.readable:
        _unreadable_divergence(ctx, branch)
        return None
    sync = _models._WorktreeSync(
        wt, branch, divergence.ahead, divergence.behind,
        fetched_tip=divergence.tip,
    )
    if _reconciled_before_the_rebase(ctx, pr, sync, conflict_round, pr_number):
        return None

    if not _rebase._fetch_base_ref(ctx, wt):
        return None
    return wt


def _unreadable_divergence(
    ctx: _models._ConflictContext, branch: str,
) -> None:
    """Park a tick that could not read where its worktree stands, and stop.

    A reading that did not happen is not an in-sync branch, and only one of
    the two may be rebased over.
    """
    spec = ctx.spec
    remote_ref = f"{spec.remote_name}/{branch}"
    log.error(
        "issue=#%d resolving_conflict could not read how far its worktree "
        "stands from %s; refusing to rebase or push over a branch nothing "
        "compared", ctx.issue.number, remote_ref,
    )
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} how far this issue's worktree stands from "
        f"`{remote_ref}` could not be read, so no rebase was run and nothing "
        "was pushed: a reading that did not happen answers the same as a "
        "branch in sync, and acting on it would force-push a stale worktree "
        "over the real PR head. See orchestrator logs; the next tick fetches "
        "and reads it again.",
        reason=_state._REASON_UNREADABLE_DIVERGENCE,
        once=True,
    )


def _reconciled_before_the_rebase(
    ctx: _models._ConflictContext,
    pr,
    sync: _models._WorktreeSync,
    conflict_round: int,
    pr_number,
) -> bool:
    """Whether this tick is finished before the base rebase may run."""
    if _transitions._finished_settled_round(
        ctx, sync, conflict_round, pr_number,
    ):
        return True
    guard = _divergence._guard_diverged_worktree(ctx, pr, sync)
    if guard.parked:
        return True
    if _resumes_the_dev(ctx, pr, pr_number, conflict_round, sync):
        return True
    return sync.ahead > 0 and _divergence._push_recovered_commits(
        ctx, sync, conflict_round, pr_number, guard.publish_lease,
    )


def _resumes_the_dev(
    ctx: _models._ConflictContext,
    pr,
    pr_number,
    conflict_round: int,
    sync: _models._WorktreeSync,
) -> bool:
    """Whether an unreadable tree, or what `_resumed` asks behind it, ends this tick.

    A tree nothing could READ parks ahead of both resumes; a merely DIRTY one stops neither.
    """
    if not _worktree_status._worktree_status(sync.worktree).readable:
        _conflict_parks._park_unreadable_worktree(ctx)
        return True
    return _resumed(ctx, pr, pr_number, conflict_round, sync)


def _resumed(
    ctx: _models._ConflictContext,
    pr,
    pr_number,
    conflict_round: int,
    sync: _models._WorktreeSync,
) -> bool:
    """Whether this tick ends on a human's edit, a saved report still owed, or a park that waits on a human.

    A checkout AHEAD of its remote stops the edit, which FALLS THROUGH
    unconsumed, and a settled round still owed there stops the reply too.
    """
    edited = _drift._detect_user_content_change(ctx.gh, ctx.issue, ctx.state)
    if edited is not None and sync.ahead <= 0:
        _resume._resume_on_user_content_change(ctx, pr_number)
        return True
    if _rebase._settles_the_saved_report(ctx, sync):
        return True
    if not _conflict_parks._waits_on_a_human(ctx.state):
        return False
    if sync.ahead > 0 and _transitions._settled_round_owed(ctx.state)[0]:
        return False
    _resume._resume_awaiting_human(ctx, conflict_round, pr)
    return True
