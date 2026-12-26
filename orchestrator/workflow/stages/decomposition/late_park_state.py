# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The durable claim a late park and its generation make together.

Park reasons and pinned keys belong beside the predicates that read them.
Every late writer commits its generation through this owner, so a park and
whatever the step staged reach GitHub in one write. Notice delivery may only
follow that write; its own recovery owner reads the same state predicates.

The consumed-comment watermark is shared with later workflow stages. A reply
spent here must never become fresh feedback when the issue advances, and a
malformed or older reading must never lower the watermark.

What each consumed baseline protects, and which parks a fresh attempt
retires, are under "Late generation state" and "The late run" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import retry_values as _retry_values, thread_delivery as _thread_delivery
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import late_content as _late_content, late_notice as _late_notice
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSignal
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

_AWAITING_HUMAN = "awaiting_human"

_PARK_REASON = "park_reason"

# The issue-wide record of what the workflow has already acted on. Shared with
# every other stage, which is why this mode has to keep it moving: a reply this
# mode read and acted on is one the later validating -> in_review handoff must
# not find again as fresh PR feedback.
_LAST_ACTION_COMMENT_ID = "last_action_comment_id"

# The issue-wide requirements baseline every stage's drift check compares
# against. Written here only from a reading this mode consumed, never from one
# it merely observed -- which `late_issue_baseline` records beside it instead.
_USER_CONTENT_HASH = "user_content_hash"

# Every way this mode hands an issue back, spelled once because each is a
# durable pinned value and because the set below is read against them.
PARK_HOLD_FAILED = "late_plan_pr_hold_failed"
PARK_INCOMPLETE = "late_generation_incomplete"
PARK_WORKTREE_MISSING = "late_worktree_missing"
# The recorded commits are HERE-or-not, which is a different answer
# from a checkout that is gone: the worktree can be present and still
# not hold the pair, on a host the branch never reached.
PARK_EVIDENCE_MISSING = "late_evidence_missing"
PARK_WORKTREE_MUTATED = "late_worktree_mutated"
PARK_TIMEOUT = "late_adjudicator_timeout"
PARK_UNPARSED = "late_manifest_invalid"
PARK_UNRECORDABLE = "late_result_unrecordable"
PARK_OWNER_UNREADABLE = "late_owner_unreadable"
PARK_SNAPSHOT_FAILED = "late_snapshot_failed"
PARK_CHILDREN_FAILED = "late_children_failed"
PARK_SUPERSESSION_FAILED = "late_supersession_failed"
PARK_PR_UNRECONCILED = "late_pr_unreconciled"
PARK_QUESTION = "late_question"
PARK_CONTENT_DRIFT = "late_content_drift"
PARK_REVISION_DIRTY = "late_revision_dirty"
PARK_REVISION_UNMEASURED = "late_revision_unmeasured"
PARK_REVISION_UNANSWERED = "late_revision_unanswered"
# What an adjudication that could not split the candidate hands back under.
# The agent has answered the question it was asked and the answer is that this
# oversized change stays one change, which is a thing only a human may
# license: the park is the workflow saying so and waiting.
PARK_SINGLE_DECISION = "late_single_decision"

# The shared spawn budget's own park, spelled by the engine that decides it
# rather than again here. A late adjudication is charged to the same per-issue
# day of tokens every other agent run is, so what stops it when that day is
# spent is the same durable reason every other stage's gate takes -- and it has
# to READ as that reason, because the tick that meets it next may be an initial
# decomposition rather than an adjudication.
PARK_RETRY_CAP = _retry_values.PARK_RETRY_CAP

# The parks a fresh attempt answers, and therefore retires before it runs. Why
# the eight left out stand is in `docs/state-machine.md#pinned-state`.
_SUPERSEDED_PARKS = frozenset((
    PARK_HOLD_FAILED,
    PARK_EVIDENCE_MISSING,
    PARK_INCOMPLETE,
    PARK_WORKTREE_MISSING,
    PARK_WORKTREE_MUTATED,
    PARK_TIMEOUT,
    PARK_UNPARSED,
    PARK_UNRECORDABLE,
    PARK_PR_UNRECONCILED,
    PARK_SNAPSHOT_FAILED,
    PARK_CHILDREN_FAILED,
    PARK_SUPERSESSION_FAILED,
))


def _stands_already(context: _LateContext, reason: str) -> bool:
    """Whether this issue is already parked for exactly this reason.

    A park this tick retired into memory counts as standing, and one whose
    sentence is still owed does not.
    """
    if context.retired_park == reason:
        return True
    if not _stands_for(context, reason):
        return False
    return _late_notice._owed_notice(context) is None


def _stands_for(context: _LateContext, reason: str) -> bool:
    """Whether this issue is parked, right now, for exactly this reason.

    The flag alone, with nothing said about whether anybody was told. Asked by
    the steps that RETIRE a park -- which is owed to a park either way -- as
    against the ones that decide whether to repeat its notice.
    """
    if not context.state.get(_AWAITING_HUMAN):
        return False
    return context.state.get(_PARK_REASON) == reason


def _stands_parked(context: _LateContext) -> bool:
    """Whether this issue is already stopped waiting on a human.
    """
    return bool(context.state.get(_AWAITING_HUMAN))


def _consume_reading(
    context: _LateContext, signal: _LateContentSignal,
) -> None:
    """Record one content reading as consumed, on every baseline that reads it.

    A reading that still WITHHOLDS guidance moves the shared watermark alone,
    leaving the late fingerprints and `user_content_hash` where they were. In
    memory only: each caller's own write is what makes the consumption durable.
    """
    _mark_replies_read(context, signal.fingerprint.comment_watermark_id)
    if signal.withheld:
        return
    context.generation = _late_content._rebaselined(
        context.generation, signal.fingerprint,
    )
    context.state.set(_USER_CONTENT_HASH, signal.requirements_hash)


def _mark_replies_read(context: _LateContext, through) -> None:
    """Record the trusted conversation this tick acted on as read, issue-wide.

    A one-way ratchet to `through`, the highest TRUSTED comment folded in.
    Acted on is not delivered: the delivered stretch follows only where
    `thread_delivery.DeliveredThread.carry` finds nothing anybody is owed.
    """
    if not _pinned_values.whole_number(through):
        return
    prior = context.state.get(_LAST_ACTION_COMMENT_ID)
    if not _pinned_values.whole_number(prior) or through > prior:
        context.state.set(_LAST_ACTION_COMMENT_ID, through)
        _thread_delivery.DeliveredThread.read(context.state).carry(
            through, context.gh, context.issue, context.state,
        )


def _persist(context: _LateContext) -> None:
    """Write the generation this tick reached, and the state around it."""
    _late_state.write_late_generation(context.state, context.generation)
    context.gh.write_pinned_state(context.issue, context.state)
