# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Conflict-round receipts and the validated handoff to review.

A resolution the size gate routes to an adjudication or lands leaves its outcome
and exact head in the gate's own write, for a later tick.
Recovery proves that head before incrementing the round, clearing its park
and receipt, and moving the issue to validation. Whatever report debt a round
that rewrote the pull request's head leaves (`report_debt`) is recorded first,
on the tick that pushed and on the one a crash sent back to finish it alike. The count is
written ahead of the relabel (`handoff`). What each receipt covers is
in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
("Content updates onto the pull request this stage already has").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_keys as _pinned_keys
from orchestrator.workflow.engine import usage as _usage
from orchestrator.workflow.stages.conflicts import (
    handoff as _handoff,
    models as _models,
    parks as _conflict_parks,
    report_debt as _report_debt,
    resume_records as _resume_records,
    state as _state,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
)

# The rounds that REWRITE the pull request's head and so may owe the report debt, which a body edit's round does not.
_BASE_REBASED_CLEAN = "base_rebased_clean"

_AGENT_RESOLVED = "agent_resolved"

_RECOVERED_PUSH = "recovered_push"

_REWRITES = frozenset((_BASE_REBASED_CLEAN, _AGENT_RESOLVED, _RECOVERED_PUSH))


def _emit_conflict_round_incremented(
    ctx: _models._ConflictContext,
    *,
    pr_number: int,
    new_round: int,
    outcome: str,
    sha: str | None = None,
) -> None:
    """Offer a `conflict_round` audit event when the counter ticks.

    `outcome` distinguishes the increment cause so a tail of the JSONL sink
    can attribute rounds without re-reading the surrounding code.
    """
    ctx.gh.emit_event(
        "conflict_round",
        issue_number=ctx.issue.number,
        stage="resolving_conflict",
        pr_number=int(pr_number),
        sha=sha or None,
        action="incremented",
        conflict_round=int(new_round),
        outcome=outcome,
        review_round=int(ctx.state.get(_pinned_keys.REVIEW_ROUND) or 0),
        retry_count=ctx.state.get(_pinned_keys.RETRY_COUNT),
    )


def _hand_resolved_round_to_validating(
    ctx: _models._ConflictContext,
    conflict_round: int,
    pr_number,
    *,
    outcome: str,
    sha: str | None,
) -> None:
    """Record a pushed conflict-resolution round and hand back to `validating`.

    Any report debt of a round that rewrote the head, the count, the audit event, and the label, in that order,
    so the count is written before the move it pays for and the event that reports it. A debt the pinned comment
    has no room for holds the whole tail behind its park, with nothing counted or relabelled.
    """
    if outcome in _REWRITES and not _report_debt._records_the_rewrite(ctx, sha or ""):
        return
    _counts_the_round(ctx, conflict_round)
    _conflict_parks._left_unparked(ctx)
    _handoff._writes_the_count(ctx, sha)
    _emit_conflict_round_incremented(
        ctx,
        pr_number=int(pr_number),
        new_round=conflict_round + 1,
        outcome=outcome,
        sha=sha,
    )
    _handoff._moves_on(ctx)


def _settles_the_held_round(outcome: str, sha: str | None):
    """The round a push owes this stage, named for the gate to write down inside its own write.

    The tick that resumes a hold finishes the ORIGINAL outcome from it rather
    than re-deriving a wrong one.
    """
    return _late_gate_models._Spends(fields=(
        (_state._SETTLED_OUTCOME, outcome),
        (_state._SETTLED_SHA, sha or ""),
    ))


def _settled_round_owed(state: PinnedState) -> tuple[str, str]:
    """The round a receipt names as still to be counted.

    An outcome and a whole object id naming the head it produced; either one
    missing is no receipt at all, and both come back empty.
    """
    settled = _formats.as_hex(
        state.get(_state._SETTLED_SHA), _formats.COMMIT_LENGTHS,
    )
    outcome = state.get(_state._SETTLED_OUTCOME)
    if not outcome or not settled:
        return ("", "")
    return (str(outcome), settled)


def _finished_settled_round(
    ctx: _models._ConflictContext,
    sync: _models._WorktreeSync,
    conflict_round: int,
    pr_number,
) -> bool:
    """Finish a round whose commit reached the pull request and whose own tail never ran; True where the tick ends.

    A round already counted whose move to `validating` never landed is asked
    first of all: it owes the label and nothing else, so nothing behind it may
    count it again or start a new attempt over the head it handed on.

    The debt of a head a recovered push published ahead of a rebase is recorded
    next, and one the comment has no room for ends the tick behind its park.

    The receipt is finished only over a checkout in sync with its remote AND standing on the head
    it names, and is left standing otherwise: a routed hold writes it ahead of any push, so it
    can name a commit that never landed. Why the counters alone do not prove that head is in
    `docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
    """
    if _handoff._makes_the_owed_move(ctx, sync) or not _report_debt._records_the_owed_preamble(
        ctx, sync.fetched_tip,
    ):
        return True
    outcome, settled = _settled_round_owed(ctx.state)
    if not outcome or pr_number is None:
        return False
    if sync.ahead > 0 or sync.behind > 0:
        return False
    if not _handoff._standing_on(ctx, sync.worktree, settled):
        return False
    _hand_resolved_round_to_validating(
        ctx, conflict_round, pr_number, outcome=outcome, sha=settled,
    )
    return True


def _counts_the_round(ctx: _models._ConflictContext, conflict_round: int) -> None:
    """Stage what a paid round leaves: its count, and no receipt still owing it.

    `review_round` resets, since validation must approve the head this round
    left; `conflict_round` is bumped and
    `last_conflict_resolved_at` stamped.

    The receipt is dropped here, by the tail rather than by the reader above,
    so a recovered-commit push that publishes a held resolution on its own --
    reaching the tail under its own outcome -- leaves nothing behind for a
    later tick to finish a second time. So is the publication a body edit's
    resume recorded with its report (`resume_records`), whichever road pushed
    it -- unless a report is still unbound.
    """
    ctx.state.set(_pinned_keys.REVIEW_ROUND, 0)
    ctx.state.set(_pinned_keys.CONFLICT_ROUND, conflict_round + 1)
    ctx.state.set("last_conflict_resolved_at", _usage._now_iso())
    ctx.state.set(_state._SETTLED_OUTCOME, None)
    ctx.state.set(_state._SETTLED_SHA, None)
    _resume_records._forgets_the_candidate(ctx.state)
