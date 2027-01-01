# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The label move the in_review stage owes `workflow:validating`, and what says so.

`in_review_handoff_pending` marks that move until a write behind the relabel takes
it off. Why it goes down with the fresh round, ahead of the relabel, and comes off
behind it is in `docs/state-machine.md#pinned-state` ("Pinned state", under the
label move `in_review` owes).
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_delivery as _report_delivery,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    review_verdicts as _verdicts,
)

_HANDOFF_PENDING = "in_review_handoff_pending"


def owes_validating_a_move(state: PinnedState) -> bool:
    """Whether the approval this label stands on no longer covers the work, by the pinned records.

    A report still owed, the marker of an owed move, or an approval of some
    other report than the current one, of other requirements than the drift
    baseline holds the issue to, or beside no evidence claim -- each answered
    by the same move.
    """
    approval_stands = (
        _review_subjects.approval_covers_current(state)
        and approval_covers_requirements(state)
        and approval_claims_evidence(state)
    )
    return (
        _report_delivery.owes_a_report(state)
        or bool(state.get(_HANDOFF_PENDING))
        or not approval_stands
    )


def approval_claims_evidence(state: PinnedState) -> bool:
    """Whether the recorded approval names, read whole, the evidence it was proved over.

    A claim absent, `null`, or not read whole rests on no evidence. Whether the
    evidence a whole claim names still proves is not asked here.
    """
    recorded = state.get(_approved_evidence.APPROVED_EVIDENCE)
    return _verdicts.EvidenceClaim.read(recorded) is not None


def approval_covers_requirements(state: PinnedState) -> bool:
    """Whether the recorded approval was given the requirements the baseline holds.

    An approval with no record read whole names no requirements, and covers none.
    Only the pinned records are compared: an edit the baseline has not taken is not
    seen here.
    """
    approved = _review_subjects.ReviewSubject.requirements_recorded_in(
        state.get(_review_subjects.APPROVED_SUBJECT),
    )
    return approved is not None and approved == state.get(_pinned_keys.USER_CONTENT_HASH)


def stages_the_handoff(
    state: PinnedState, *, owed_publication: bool,
) -> None:
    """Stage every field the hand-back writes ahead of the label it moves.

    `owed_publication` is whether a publication this move is for is still to
    come -- a report not settled, or an edit its resume never answered at all
    -- which is what earns the record that its round is already reset.
    """
    if owed_publication:
        state.set(_report_delivery.OWED_ROUND_RESET, True)
    state.set(_HANDOFF_PENDING, True)
    state.set(_pinned_keys.REVIEW_ROUND, 0)
