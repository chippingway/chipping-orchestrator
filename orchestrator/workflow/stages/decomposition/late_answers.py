# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What trusted answers to late parks earn and the watermark they consume.

Certification, reverted edits, and question replies preserve their distinct
effects. Consumption rebaselines the same frozen generation and persists the
reply watermark and the issue-wide requirements baseline off that one reading;
a bare continue cannot answer a decomposer question. What each answer earns is
in `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the
humans can still change while a candidate is frozen").
"""
from __future__ import annotations

from orchestrator.workflow.engine import comments as _comments, park_watermarks as _park_watermarks
from orchestrator.workflow.stages.decomposition import (
    late_authorize as _late_authorize,
    late_owed_replies as _late_owed_replies,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    late_revision as _late_revision,
    late_session as _late_session,
)
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSettlement, _LateContentSignal
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition

# The parks whose retry is the revision's own post-run reconciliation rather
# than another developer run. A park left out of this set would be no park at all: the
# next tick would fall through to adjudicating the very candidate it holds.
_REVISION_PARKS = frozenset((
    _late_park_state.PARK_REVISION_DIRTY,
    _late_park_state.PARK_REVISION_UNMEASURED,
    _late_park_state.PARK_REVISION_UNANSWERED,
))

_CERTIFIED_NOTICE = (
    ":white_check_mark: the frozen candidate was certified against the "
    "updated issue; resuming its adjudication."
)

_REOPENED_NOTICE = (
    ":arrows_counterclockwise: thanks -- re-running the late decomposer "
    "against your answer."
)

_REVERTED_NOTICE = (
    ":leftwards_arrow_with_hook: the edit was taken back; the frozen "
    "candidate matches this issue again and its adjudication is resuming."
)


def _park_answer(standing: str | None):
    """The owner that reads a reply to the park this issue is standing on.

    None for an issue standing on nothing of this mode's -- including a park
    another stage left, which is not this owner's to answer.
    """
    if standing == _late_park_state.PARK_CONTENT_DRIFT:
        return _reverted
    if standing in _REVISION_PARKS:
        return _late_revision._retry_revision
    if standing == _late_park_state.PARK_QUESTION:
        return _answered_question
    if standing == _late_park_state.PARK_SINGLE_DECISION:
        return _late_authorize._answered_single
    return None


def _reverted(
    context: _LateContext, signal: _LateContentSignal,
) -> _LateContentSettlement:
    """Answer a drift park the requirements themselves took back.

    Guidance, fresh or withheld, goes to the developer. With none, the park is
    cleared and the recorded verdict -- taken against exactly these
    requirements -- still stands.
    """
    if signal.guidance or signal.withheld:
        return _late_revision._revise_from_guidance(context, signal)
    _late_parks._answer_park(context)
    _comments._post_issue_comment(
        context.gh, context.issue, context.state, _REVERTED_NOTICE,
    )
    return _consumed(context, signal)


def _certified(
    context: _LateContext, signal: _LateContentSignal,
) -> _LateContentSettlement:
    """Take the human's word that the frozen candidate still applies.

    The whole fingerprint moves onto the content as it now reads, which is
    what the certificate is: the same commit, the same generation, nothing
    about the candidate re-derived and no developer paid for.

    What the certificate does NOT cover is a verdict, so any recorded one is
    dropped and the adjudication is earned again. Reached only with nothing
    withheld.
    """
    _late_session._drop_late_result(context.state)
    _late_parks._answer_park(context)
    _comments._post_issue_comment(
        context.gh, context.issue, context.state, _CERTIFIED_NOTICE,
    )
    return _consumed(context, signal)


def _answered_question(
    context: _LateContext, signal: _LateContentSignal,
) -> _LateContentSettlement:
    """Reopen a categorized question, but only for a real answer.

    Guidance drops the recorded outcome, marks the tick as answering, and is
    owed a whole quote; beside withheld guidance it goes to the developer
    instead. A bare continue is consumed and refused once, and the park stays
    exactly where it is.
    """
    if signal.guidance and signal.withheld:
        return _late_revision._revise_from_guidance(context, signal)
    if signal.guidance:
        _late_session._drop_late_result(context.state)
        context.answering = True
        _late_parks._answer_park(context)
        _comments._post_issue_comment(
            context.gh, context.issue, context.state, _REOPENED_NOTICE,
        )
        _late_owed_replies._owe(context, signal.guidance)
        return _consumed(context, signal)
    if signal.bare_continue:
        # Nothing handed over to consume: `_consumed` below settles the shared
        # watermark from this signal's own frozen fingerprint, which already
        # covers the command. The refusal itself needs no crossing either --
        # this mode reads the thread through the id ledger, so our own note is
        # dropped where it is read rather than skipped by a mark.
        _park_watermarks._refuse_parked_continue(
            context.gh, context.issue, context.state,
        )
        return _consumed(
            context, signal, disposition=_LateDisposition.PARKED,
        )
    return _LateContentSettlement()


def _consumed(
    context: _LateContext,
    signal: _LateContentSignal,
    *,
    disposition: _LateDisposition | None = None,
) -> _LateContentSettlement:
    """Fold fresh trusted conversation into the baselines that cover it.

    All three of them, in the one write: this mode's own fingerprints, the
    shared `last_action_comment_id`, and the issue-wide `user_content_hash`,
    each taken off the same frozen reading -- see `late_park_state` for which
    reader each one stops. A reading handed
    on undelivered while it still withholds guidance moves the shared one
    alone: nothing this answer runs reads those words, so they are kept for
    the reading that will.
    """
    _late_park_state._consume_reading(context, signal)
    _late_park_state._persist(context)
    return _LateContentSettlement(disposition=disposition, persisted=True)
