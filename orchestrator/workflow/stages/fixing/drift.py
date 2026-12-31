# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hand a parked fix whose branch has drifted to the stage that rebases and publishes it.

Which parks arrive here, why nobody else rebases their worktree, and what the two shapes of drift are read from
are in `docs/state-machine.md#_handle_fixing-label-workflowfixing` (its worktree-drift dead-lock breaker).
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.git import commit_counts as _commit_counts
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import comments as _comments
from orchestrator.workflow.stages.fixing import models as _models
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def _stale_pr_head_reason(base_ref: str, pr_head: str, local_head: str) -> str:
    """Word a checkout level with base whose head is not the live PR head.

    It is worded as a stale PR head, though only the two SHAs were compared: an
    unpushed fix or a moved remote differs the same way.
    """
    pr_short = pr_head[:8]
    local_short = local_head[:8]
    return (
        f"already rebased onto `{base_ref}`, but the PR head "
        f"(`{pr_short}`) is stale (local `{local_short}`)"
    )


def _fixing_drift_reason(
    ctx: _models._FixingContext, wt: Path, base_ref: str,
) -> str | None:
    """Word which shape of drift a parked `fixing` worktree shows, or return ``None`` when nothing read shows either,
    a count or a head nobody could read included.

    Behind `<remote>/<base>` is one shape. On base with a local HEAD other than
    the live PR head is the other, and whether anything may be published over
    that head is `conflicts/divergence`'s to decide.

    Counts over the base the tick's one fetch left (`_refresh_base_and_worktrees`)
    and fetches nothing: a stale ref can miss an advance, which goes unseen for
    this tick. What a rerouted branch then needs is `conflicts/routing`'s to read.
    """
    behind = _commit_counts._commit_count(wt, f"HEAD..{base_ref}")
    if behind is None:
        return None

    if behind > 0:
        return f"{behind} commit(s) behind `{base_ref}`"

    local_head = _verification_probes._head_sha(wt) or ""
    pr_head = getattr(getattr(ctx.pr, "head", None), "sha", None) or ""
    if local_head and pr_head and local_head != pr_head:
        return _stale_pr_head_reason(base_ref, pr_head, local_head)
    return None


def _post_fixing_conflict_notice(
    ctx: _models._FixingContext, pr_number: int, drift_reason: str,
) -> None:
    """Post the worktree-drift reroute notice to the PR; a failed post is logged and swallowed."""
    try:
        _comments._post_pr_comment(
            ctx.gh, pr_number, ctx.state,
            f":mag: PR worktree is out of sync ({drift_reason}) and the "
            f"`{WorkflowLabel.FIXING}` fix-loop is parked on a stuck transient "
            "condition that the self-recovery could not clear. Routing "
            f"`{WorkflowLabel.FIXING}` -> "
            f"`{WorkflowLabel.RESOLVING_CONFLICT}` to reconcile the branch "
            "before the next reviewer round.",
        )
    except Exception:
        log.exception(
            "issue=#%s could not post worktree-drift reroute notice to PR #%s",
            ctx.issue.number, pr_number,
        )


def _route_parked_fixing_to_conflict(
    ctx: _models._FixingContext, drift_reason: str,
) -> None:
    """Clear the park and relabel a drifted `fixing` worktree to `resolving_conflict`."""
    pr_number = int(ctx.state.get(_pinned_keys.PR_NUMBER))
    # Seeded only when absent, so a re-entry preserves the cap counter.
    if ctx.state.get(_pinned_keys.CONFLICT_ROUND) is None:
        ctx.state.set(_pinned_keys.CONFLICT_ROUND, 0)
    ctx.state.clear_park()
    _post_fixing_conflict_notice(ctx, pr_number, drift_reason)
    ctx.gh.emit_event(
        "conflict_round",
        issue_number=ctx.issue.number,
        stage="fixing",
        pr_number=pr_number,
        sha=getattr(getattr(ctx.pr, "head", None), "sha", None) or None,
        action="entered",
        conflict_round=int(ctx.state.get(_pinned_keys.CONFLICT_ROUND) or 0),
        review_round=int(ctx.state.get(_pinned_keys.REVIEW_ROUND) or 0),
        retry_count=ctx.state.get(_pinned_keys.RETRY_COUNT),
    )
    log.info(
        "issue=#%s parked `fixing` worktree is out of sync (%s); routing -> "
        "resolving_conflict",
        ctx.issue.number, drift_reason,
    )
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.RESOLVING_CONFLICT)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _reconcile_parked_fixing(ctx: _models._FixingContext) -> bool:
    """Hand a stuck transient `fixing` park to
    `resolving_conflict` on worktree drift.

    Returns False (issue stays parked) when the worktree is missing, reads
    dirty (an operator may be inspecting the loose files), or shows no drift,
    and True after routing the drift to `resolving_conflict`.

    The branch is resolved first: the reroute hands the issue to a stage that
    rebases and publishes it, so a record naming no branch live work may use
    is refused (`naming.BranchRefused`) before it is relabelled there -- and
    so is a checkout standing at the issue's path that is not proven its own
    (`creation._retained_checkout`), whose drift would otherwise be read.
    """
    _naming._resolve_branch_name(ctx.state, ctx.spec, ctx.issue.number)
    spec = ctx.spec
    wt = _worktree_creation._retained_checkout(spec, ctx.issue.number, rebasing=True)
    if wt is None:
        return False
    if _worktree_status._worktree_dirty_files(wt):
        return False

    base_ref = f"{spec.remote_name}/{spec.base_branch}"
    drift_reason = _fixing_drift_reason(ctx, wt, base_ref)
    if drift_reason is None:
        return False

    _route_parked_fixing_to_conflict(ctx, drift_reason)
    return True
