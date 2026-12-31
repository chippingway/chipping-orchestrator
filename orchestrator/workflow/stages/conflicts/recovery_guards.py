# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Recovery refusals for an unreadable head, an unpinned lease, a dirty checkout, or undescribed work.

A recovered push needs the exact commit and remote tip its proof named.
A status read that failed cannot establish a clean tree. Each refusal keeps
the recovered work in place, and is specified in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`.
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator import config
from orchestrator.git.verification import status as _worktree_status
from orchestrator.workflow.engine import (
    report_delivery_state as _delivery_state,
    report_record_state as _record_state,
)
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    parks as _conflict_parks,
    resume_records as _resume_records,
    state as _state,
)
from orchestrator.workflow.stages.validating import drift_reports as _drift_reports, report_hold as _report_hold
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")



_UNNAMEABLE_PUSH_PARK = (
    "{mentions} this issue's worktree carries {ahead} commit(s) an earlier "
    "tick never pushed, and the commit they leave the branch on could not be "
    "read. That id is what the push would be named against, so without it "
    "anything committed over the worktree before the push goes out in its "
    "place -- under a lease proved against the head the branch used to be on. "
    "It is also what a round this push finishes is recorded under, in the "
    "audit event and in the receipt a size-gate hold leaves behind, and a "
    "receipt naming no commit is one no later tick can prove. Nothing was "
    "pushed and nothing was discarded. Repair the checkout so its head reads, "
    "and the next tick publishes them again."
)


def _parked_unnameable_push(
    ctx: _models._ConflictContext,
    sync: _models._WorktreeSync,
    recovered_sha: str,
) -> bool:
    """Refuse a recovered push whose commit nothing could read."""
    if recovered_sha:
        return False
    log.error(
        "issue=#%d resolving_conflict: nothing could read the commit %d "
        "recovered commit(s) leave the branch on; refusing to publish a push "
        "nothing could name",
        ctx.issue.number, sync.ahead,
    )
    _conflict_parks._park_conflict(
        ctx,
        _UNNAMEABLE_PUSH_PARK.format(
            mentions=config.HITL_MENTIONS, ahead=sync.ahead,
        ),
        reason=_state._REASON_UNREADABLE_HEAD,
        once=True,
    )
    return True


def _parked_unpinnable_recovery(
    ctx: _models._ConflictContext,
    sync: _models._WorktreeSync,
    lease: str,
) -> bool:
    """Refuse a recovered push with no head to pin itself against, rather than pin it to one read at push time."""
    if lease:
        return False
    spec = ctx.spec
    remote_ref = f"{spec.remote_name}/{sync.branch}"
    log.error(
        "issue=#%d resolving_conflict: %d recovered commit(s) are ahead of "
        "%s and nothing could name the head they were proved against; "
        "refusing to force-push under a lease git would take for itself",
        ctx.issue.number, sync.ahead, remote_ref,
    )
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} this issue's worktree carries {sync.ahead} "
        f"commit(s) an earlier tick never pushed, and the head `{remote_ref}` "
        "was standing on when that was established could not be read -- so "
        "there is nothing to pin the force-push against, and pinning it to "
        "the head read now would adopt whatever landed while the commits were "
        "waiting. Nothing was pushed and nothing was discarded. The next tick "
        "fetches and reads it again.",
        reason=_state._REASON_UNPINNABLE_RECOVERY,
        once=True,
    )
    return True


def _parked_dirty_recovery(
    ctx: _models._ConflictContext, wt: Path,
) -> bool:
    """Refuse a recovered push taken over a tree nothing proved clean.

    An unreadable status parks under a transient reason of its own.
    """
    tree = _worktree_status._worktree_status(wt)
    if tree.is_clean:
        return False
    if not tree.readable:
        _conflict_parks._park_unreadable_worktree(ctx)
        return True
    _conflict_parks._park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} worktree has {len(tree.paths)} "
        "uncommitted change(s) alongside recovered conflict "
        "resolution; refusing to push an incomplete branch. "
        "Resolve the dirty tree manually before resuming.",
        reason="dirty_worktree",
    )
    return True


def _parked_undescribed_push(
    ctx: _models._ConflictContext, recovered_sha: str,
) -> bool:
    """Refuse a recovered push that a report this issue still owes would not describe.

    A report owed and unrecorded, or bound and unsettled with no delivery beside
    it to replace it, goes to the settling half of the review hold. Any other
    push is `resume_records._refuses_another_head`'s to refuse.
    """
    bound = _record_state.carries_pending_report(
        ctx.state,
    ) and not _delivery_state.carries_delivered_report(ctx.state)
    if bound or _drift_reports._owes_an_unrecorded_report(ctx.state):
        return _report_hold._owed_report_holds(
            ctx.gh, ctx.spec, ctx.issue, ctx.state, WorkflowLabel.RESOLVING_CONFLICT,
        )
    return _resume_records._refuses_another_head(ctx, recovered_sha)
