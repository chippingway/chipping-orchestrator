# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a tick that arrived `awaiting_human` is allowed to do about it.

The order its answers are asked in, and which parks each may take, are in
`docs/state-machine.md#_handle_fixing-label-workflowfixing`. Whatever none of
them claims is left parked for a human to answer.
"""
from __future__ import annotations

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
    report_delivery as _report_delivery,
)
from orchestrator.workflow.stages.fixing import (
    bookmarks as _bookmarks,
    continue_command as _continue_command,
    drift as _drift,
    feedback as _feedback,
    models as _models,
    report_recovery as _report_recovery,
    reporting as _reporting,
    state as _state,
)
from orchestrator.workflow.stages.implementing import (
    late_publication_state as _late_publication_state,
)
from orchestrator.workflow.stages.validating import recovery as _validating_recovery, state as _validating_state
from orchestrator.workflow.state import WorkflowLabel

_HANDLED = _models._ParkedFixingDecision(stop=True)

# The silent-recovery answers that end the tick where they are found.
_ENDS_THE_TICK_AS_FOUND = frozenset((
    _validating_state._OUTCOME_HELD, _validating_state._OUTCOME_UNSETTLED,
))


def _dispatch_continue_command(
    ctx: _models._FixingContext, feedback: _models._FixingFeedback,
) -> _models._ParkedFixingDecision | None:
    """Apply a `/orchestrator continue` command to a parked tick.

    Returns a `_ParkedFixingDecision` for every road a resolved command takes:
    a refused content-free continue stops the tick, and an accepted replay and
    a PASSTHROUGH both clear the park and hand the resume the batch it may
    quote. ``None`` is any other action, which that owner does not return.

    The passthrough is the command arriving WITH something to act on where no
    preserved batch is replayed, and it hands over that reading as
    `continue_command._carried_fresh_feedback` filters it. The session is left
    ALONE there, whatever the park was filed for.
    """
    action, replay_items = _continue_command._handle_continue_command(ctx, feedback)
    if action == "refuse":
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return _HANDLED
    if action == "passthrough":
        replay_items = _continue_command._carried_fresh_feedback(feedback)
    elif action != "replay":
        return None
    ctx.state.clear_park()
    return _models._ParkedFixingDecision(stop=False, replay_batch=replay_items)


def _dispatch_validating_recovery(
    ctx: _models._FixingContext,
    feedback: _models._FixingFeedback,
    park_reason,
    *,
    answered: bool,
) -> _models._ParkedFixingDecision | None:
    """Attempt silent recovery of a transient park no fresh comment answers.

    Returns a stop-decision once a recovery was attempted, whatever it
    answered, or ``None`` where a fresh comment stands or the park is not one
    this road may answer (`_recovers_without_a_human`).

    Only `stuck` reaches the drift reroute, never an `unsettled` branch reading.
    `answered` (`feedback._read_by_an_owed_report`) counts as no fresh comment.
    """
    owes = _report_delivery.owes_a_report(ctx.state)
    if (
        (feedback.all_items and not answered)
        or park_reason not in _validating_state._VALIDATING_TRANSIENT_PARK_REASONS
        or not _recovers_without_a_human(ctx.state, park_reason, owes=owes)
    ):
        return None

    recovery = _validating_recovery._try_recover_validating_transient_park(
        ctx.gh, ctx.spec, ctx.issue, ctx.state,
    )
    if recovery in _ENDS_THE_TICK_AS_FOUND:
        return _HANDLED
    if recovery == _validating_state._OUTCOME_STUCK:
        _drift._reconcile_parked_fixing(ctx)
        return _HANDLED

    # Ahead of the write that clears the park: a tick dying between the two
    # leaves the follow-up on the thread for the next one to find.
    followup = _validating_recovery._recovery_followup_comment(
        ctx.gh, ctx.issue, ctx.state, park_reason, recovery,
    )
    if followup is not None:
        _comments._post_issue_comment(ctx.gh, ctx.issue, ctx.state, followup)

    ctx.state.clear_park()
    if owes:
        return _settles_the_recovered_report(ctx, recovery)

    # What the round's route left standing would mis-flag the next round.
    _bookmarks._clear_pending_fix_bookmarks(ctx.state)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    return _HANDLED


def _recovers_without_a_human(state, park_reason, *, owes: bool) -> bool:
    """Whether the silent recovery may answer this transient park at all.

    The validating route's always is, with `pending_fix_at` unset.

    The in_review route is ordinarily excluded, for two reasons: a resume can advance the PR-feedback watermarks past
    a human comment even where it timed out (`resume._resume_fixing_and_dispatch_result` says when), and the shared
    helper's push can count a `review_round` (`recovery._publish_recovered_fix`), which that route RESETS rather than
    bumps -- so a deferred push could consume feedback without a fix, and could mis-account the round.

    A failed push with a report still OWED is the one shape admitted there; the round its retry is handed is
    `rounds._spends_for_an_owed_publication`'s.
    """
    if state.get(_pinned_keys.PENDING_FIX_AT) is None:
        return True
    return owes and park_reason == _validating_state._REASON_PUSH_FAILED


def _settles_the_recovered_report(
    ctx: _models._FixingContext, recovery: str,
) -> _models._ParkedFixingDecision:
    """Publish the report the recovered push was the publication for.

    The bookmarks and the round are left to the report's own record: spent here,
    they would be gone for a report whose post GitHub refused.

    The commit it is published against is read off the publication receipt, and
    only behind a retry that answered `pushed`
    (`reporting._holds_an_unpublished_report`).
    """
    published = (
        _late_publication_state._published_commit(ctx.state)
        if recovery == _validating_state._OUTCOME_PUSHED
        else ""
    )
    if _reporting._holds_an_unpublished_report(ctx, published).owed:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return _HANDLED
    _report_recovery._finishes_a_settled_round(ctx)
    return _HANDLED


def _retries_an_unproved_branch(
    ctx: _models._FixingContext,
    feedback: _models._FixingFeedback,
    park_reason,
    *,
    answered: bool,
) -> _models._ParkedFixingDecision | None:
    """Let a quiet poll take again the branch reading a bounce could not.

    The road falls through WITHOUT clearing anything, and the no-feedback bounce
    takes the reading again. Only on a quiet tick, where `answered` counts as quiet: a reply is
    the human road this park also offers.
    """
    if park_reason != _state._REASON_UNPROVED_BRANCH:
        return None
    if feedback.all_items and not answered:
        return None
    return _models._ParkedFixingDecision(stop=False)


def _dispatch_parked_fixing(
    ctx: _models._FixingContext, feedback: _models._FixingFeedback,
) -> _models._ParkedFixingDecision:
    """Reconcile a `fixing` tick that arrived with `awaiting_human` set.

    ``stop=True`` means the tick is fully handled. Every ``stop=False`` clears
    the park but one: the quiet re-read of a branch the bounce could not place
    leaves the flags as they are, so a reading that refuses again does not
    announce itself twice.
    """
    park_reason = ctx.state.get(_pinned_keys.PARK_REASON)
    # Ahead of the command and every recovery: these are the base refresh's (`docs/state-machine.md#base-refresh`).
    if park_reason in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return _HANDLED

    if _messages._parse_orchestrator_continue(feedback.issue_space):
        decision = _dispatch_continue_command(ctx, feedback)
        if decision is not None:
            return decision

    answered = _feedback._read_by_an_owed_report(ctx.state, feedback)

    for claims_the_tick in (
        _dispatch_validating_recovery, _retries_an_unproved_branch,
    ):
        decision = claims_the_tick(
            ctx, feedback, park_reason, answered=answered,
        )
        if decision is not None:
            return decision

    if answered or not feedback.all_items:
        # A real question and "nothing to change" surface as the same park, so
        # routing either would answer for the human.
        return _HANDLED

    ctx.state.clear_park()
    return _models._ParkedFixingDecision(stop=False)
