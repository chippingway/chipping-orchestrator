# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A requirements edit during the final-docs hop, and the unwind it forces.

The sentinel is staged and `review_round` is cleared BEFORE the fetch, probe,
and reset, because drift invalidates the approval whether or not the on-disk
reset succeeds, so the write of a park one of them takes carries both.

What the unwind announces, resets, and records, and what it leaves unread, is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github.comments import filter_trusted
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    drift as _engine_drift,
)
from orchestrator.workflow.stages.documenting import (
    drift_reset as _drift_reset,
    failed_pass as _failed_pass,
    models as _models,
    parks as _parks,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel


def _announce_documenting_drift(
    ctx: _models._DocumentingContext, new_hash: str,
) -> None:
    """Stage the new requirements hash and post the re-route notice."""
    ctx.state.set(_pinned_keys.USER_CONTENT_HASH, new_hash)
    _comments._post_issue_comment(
        ctx.gh, ctx.issue, ctx.state,
        ":pencil2: issue body changed; routing back to "
        f"`{WorkflowLabel.VALIDATING}` so the reviewer re-evaluates the "
        "updated requirements.",
    )


def _begin_documenting_drift_unwind(ctx: _models._DocumentingContext) -> None:
    """Stage the drift-unwind sentinel, the ended park, and `review_round=0`."""
    state = ctx.state
    state.set(_state._UNWIND_PENDING, True)
    state.clear_park()
    state.set(_pinned_keys.REVIEW_ROUND, 0)


def _reconcile_documenting_drift(ctx: _models._DocumentingContext) -> bool:
    """Unwind a requirements edit back to `validating`, launching no agent.

    Returns True when the drift path fully handled this tick (the silent
    fast-path, a reconcile park, or the relabel to `validating`); False
    when there is no drift and the normal docs flow should continue. A
    checkout at the issue's path that is not proven its own here raises
    `naming.BranchRefused` before the notice, with none posted. A later proof
    (`drift_reset`) can refuse it behind the notice, the new hash staged and
    not written.
    """
    new_hash = _engine_drift._detect_user_content_change(
        ctx.gh, ctx.issue, ctx.state,
    )
    fresh_drift = new_hash is not None
    pending_unwind = bool(ctx.state.get(_state._UNWIND_PENDING))
    if pending_unwind and not fresh_drift and _waits_on_a_reply(ctx):
        return True
    if not (fresh_drift or pending_unwind):
        return False

    standing = _worktree_creation._retained_checkout(ctx.spec, ctx.issue.number)
    if fresh_drift:
        _announce_documenting_drift(ctx, new_hash)
    _begin_documenting_drift_unwind(ctx)
    return _unwinds_the_worktree(ctx, standing)


def _waits_on_a_reply(ctx: _models._DocumentingContext) -> bool:
    """Whether a half-finished unwind, with no fresh edit, has heard nothing worth retrying for.

    While it stands parked, only a trusted reply above the boundary
    `parks._asked_since` answers is the "retry the unwind" signal.
    """
    if not ctx.state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return not filter_trusted(
        ctx.gh.comments_after(ctx.issue, _parks._asked_since(ctx.state)),
    )


def _unwinds_the_worktree(ctx: _models._DocumentingContext, wt: Path | None) -> bool:
    """Put the proven checkout `wt` back on the PR head and relabel, or hold for a human.

    Always True: both roads out of here finish the tick. With `wt` None nothing
    stands at the path and nothing is reset: a docs commit the local branch
    still carries stays on it.
    """
    if wt is not None and not _drift_reset._reset_documenting_drift_worktree(ctx, wt):
        return True
    ctx.state.set(_state._UNWIND_PENDING, False)
    ctx.state.set(_state._UNWIND_ASKED_AT, None)
    # A launch record still standing is answered too: the approval the next
    # docs pass runs under is a new one.
    _failed_pass._forget(ctx.state)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    return True
