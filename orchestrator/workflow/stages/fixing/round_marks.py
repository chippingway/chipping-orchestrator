# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the mark a settlement raised may still close the round in hand.

A settlement can apply a fixing round's bookkeeping and cannot move a label, so
the mark it leaves is a CLAIM on the next relabel, placed before it is acted on.
How the mark, the stamp of a hand-back, and the relabel behind it relate is in
`docs/state-machine.md#pinned-state` ("Pinned state", under its fix routing).
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    report_settlement_state as _settlement,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.fixing import state as _state
from orchestrator.workflow.state import WorkflowLabel

# What records that a round was opened: when the in_review route opened one, and
# the reviewer feedback the validating route opened one over. Either one
# standing over a raised mark may be a newer round's, so the mark hands
# nothing back.
_OPENED_BY = (_pinned_keys.PENDING_FIX_AT, _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID)


def _places_the_round_in_hand(state: PinnedState) -> bool:
    """Whether a relabel may be taken on what this comment says.

    True for a comment carrying no raised mark, which is every road that
    reached a relabel on its own reasons: nothing has claimed this hand-back,
    so nothing can withhold it.

    Otherwise the claim is CORRELATED, and all four readings have to hold: no
    report owed, a readable handoff settled under `workflow:fixing`, one this
    stage has not already handed back on, and neither route anchor standing.

    The settling label was read afresh ahead of the settlement's write, so it
    catches a human who moved the issue while a developer ran, whom a relabel
    would overrule. A handoff nothing can read refuses the mark too: acting on
    it could relabel past feedback nobody has read.
    """
    if not state.get(_state._SETTLED_ROUND):
        return True
    if _report_delivery.owes_a_report(state):
        return False
    handoff = _settlement.read_handoff(state)
    if handoff is None or handoff.settled_under is not WorkflowLabel.FIXING:
        return False
    if handoff.receipt == state.get(_state._HANDED_BACK_RECEIPT):
        return False
    return not any(
        state.get(recorded) is not None
        for recorded in _OPENED_BY
    )


def _stamps_the_round_handed_back(state: PinnedState) -> None:
    """Record the transaction this hand-back is closing a round on.

    A comment carrying no raised MARK stamps nothing, for the reason the docs
    section the module links gives under `fixing_round_handed_back`. A handoff
    nothing can read stamps nothing either, and no later mark correlates
    against it.

    The room is reserved by this same call when the transaction is accepted
    (`report_record_state.settled_payload`).
    """
    if not state.get(_state._SETTLED_ROUND):
        return
    handoff = _settlement.read_handoff(state)
    if handoff is not None:
        state.set(_state._HANDED_BACK_RECEIPT, handoff.receipt)


def _hand_back_left_unlanded(state: PinnedState) -> bool:
    """Whether a hand-back this stage wrote is still owed the relabel behind it.

    True while the comment reads as a hand-back left it -- no mark standing, no
    report owed, neither route anchor, and a handoff settled under
    `workflow:fixing` whose receipt is the one stamped -- and no reviewer has
    RETURNED over that settlement's report.

    Returned, and not merely launched: `review_subject` names a report no
    reviewer was ever invoked over too. A subject nobody can read names no
    reviewer handed anything.
    """
    if state.get(_state._SETTLED_ROUND) or _report_delivery.owes_a_report(state):
        return False
    handoff = _settlement.read_handoff(state)
    if handoff is None or handoff.settled_under is not WorkflowLabel.FIXING:
        return False
    if handoff.receipt != state.get(_state._HANDED_BACK_RECEIPT):
        return False
    if any(
        state.get(recorded) is not None
        for recorded in _OPENED_BY
    ):
        return False
    handed = _review_subjects.ReviewSubject.identity_recorded_in(
        state.get(_review_subjects.RETURNED_SUBJECT),
    )
    settled = (handoff.pr_number, handoff.report_revision)
    return handed is None or handed[:2] != settled
