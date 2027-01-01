# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The verification evidence an approval's squash carries onto the head it published.

`carried_onto` decides what that evidence owes the head a handoff moves the
label over, `SquashEvidence` stages what the decision writes, and
`carry_unanswered` says whether a settled carry no longer answers for its head.
What is carried, on what proof, how a carry settles, and what a refused one
leaves are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from orchestrator.git.verification import models as _verify_models
from orchestrator.github import pinned_state as _pinned_state, pinned_wire_format as _wire_format
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_evidence_models as _evidence_models,
    verification_carries as _carries,
    verification_carry_forward as _carry_forward,
    verification_current as _current,
    verification_local_runs as _local_runs,
    verification_proof as _proof,
    verification_record_state as _record_state,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.review_subjects import APPROVED_SUBJECT
from orchestrator.workflow.engine.review_verdict_records import APPROVED_EVIDENCE, EvidenceClaim, EvidenceUse
from orchestrator.workflow.engine.verification_records import (
    CURRENT_EVIDENCE,
    EVIDENCE_HISTORY,
    REVISION_FLOOR,
    CurrentEvidence,
    PendingEvidence,
)
from orchestrator.workflow.late_split import handoffs as _late_handoffs
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    review_claims as _claims,
)

log = logging.getLogger("orchestrator.workflow")

# Why evidence carried onto the head is refused where the approval does not
# rest on it (`_rests_on`), and why the move waits on a carry still owed.
_UNCLAIMED = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.DEFER,
    "the approval's evidence claim does not name the evidence carried onto the head",
)

_OWED = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "the carry the approval's squash recorded onto the head is still owed to the pull request",
)

# Why a carry is invalidated rather than recorded where the comment its write
# lands on -- another road's writes since included -- has no room for it, to
# settle it, or to invalidate it once settled.
_UNSETTLEABLE = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.DEFER,
    "the pinned comment the carry would be recorded on has no room to settle it",
)

# What invalidating the evidence writes (`_invalidates`).
INVALIDATES = (CURRENT_EVIDENCE, EVIDENCE_HISTORY, APPROVED_SUBJECT, _late_handoffs.LATE_COLLAPSE_HANDOFF)

# What recording a carry writes (`_records_the_carry`) -- or, where it could not be
# recorded, what invalidating the evidence writes instead.
CARRIES = (
    _pinned_keys.VERIFICATION_EVIDENCE_PENDING, EVIDENCE_HISTORY, REVISION_FLOOR,
    APPROVED_EVIDENCE, *INVALIDATES,
)

# The record beyond those the evidence is bound through that whether a carry
# still answers is read off (`carry_unanswered`): the approval's claim on it.
# The report debt its review subject stands only without is bound already
# (`verification_durable`).
CARRY_ANSWERS_ON = (APPROVED_EVIDENCE,)


@dataclass(frozen=True)
class SquashEvidence:
    """What the evidence a recorded approval rests on owes the head its squash published.

    Nothing (`answers`), a `carry` to record, or the verdict `refused` that
    decided against one -- HOLD for a reading nobody could take, or for a
    carry already recorded and still owed.
    `through_a_carry` is evidence that answers only through a carry already
    settled: proved whole again, its tested commit another one than the head.
    """

    carry: _carry_forward.CarryForward | None = None
    refused: _evidence_models.ReportEvidence | None = None
    through_a_carry: bool = False

    @property
    def answers(self) -> bool:
        """Whether nothing here is to be recorded, refused, or waited on."""
        return self.carry is None and self.refused is None

    @property
    def holds(self) -> bool:
        """Whether nothing was decided: a reading nobody could take, or a carry owed, for the next tick to ask again."""
        return self.refused is not None and self.refused.holds

    @property
    def writes(self) -> tuple[str, ...]:
        """Every field `stages` may write, for the guarded commit carrying it to own: none where it stages nothing."""
        if self.answers or self.holds:
            return ()
        return INVALIDATES if self.carry is None else CARRIES

    def admits(self, candidate: _pinned_state.PinnedState) -> str | None:
        """Why the complete candidate a write carrying this decision sends may not land; None where it may.

        Asked of the very candidate a guarded commit sends, not of the state the
        carry was staged on: a carry recorded where
        its settlement, or the invalidation that settlement leaves room for
        (`verification_record_state.settled_payload`), would not fit is one the
        reconciliation stands down on for want of room, owed and unpublished,
        with the move it holds. A decision that recorded no carry is
        admitted as it stands.
        """
        pending = _record_state.read_pending_evidence(candidate)
        carried = None if self.carry is None else self.carry.binding
        if carried is None or pending is None or pending.binding != carried:
            return None
        settled = _record_state.settled_payload(candidate, pending)
        if settled is not None and len(_wire_format.pinned_state_body(settled)) <= _wire_format.MAX_PINNED_BODY:
            return None
        return _UNSETTLEABLE.refusal

    def without_room(self) -> SquashEvidence:
        """This decision, where its carry has no room to be recorded or settled: refused, invalidating the evidence."""
        return replace(self, carry=None, refused=_UNSETTLEABLE, through_a_carry=False)

    def stages(self, state: _pinned_state.PinnedState, issue_number: int) -> None:
        """Stage onto `state` what this decision owes the comment; the caller writes.

        The carry and the approval's claim on it, or -- for a refusal, or a
        carry that could not be recorded -- what `_invalidates` stages. Nothing
        where the decision answers or holds.
        """
        if self.answers or self.holds:
            return
        if self.carry is None or not _records_the_carry(state, issue_number, self.carry):
            _invalidates(state)

    def drops_the_handoff(self, state: _pinned_state.PinnedState) -> None:
        """Stage the handoff dropped where the approval no longer covers what stands, and a carry it rests on with it.

        The caller writes.
        """
        if self.through_a_carry:
            _invalidates(state)
        else:
            _late_handoffs.clear_settled_handoff(state)


def carried_onto(
    reading: _proof.ProofReading, head: str | None, run: _verify_models.VerifyResult | None = None,
) -> SquashEvidence:
    """What the evidence the recorded approval rests on owes `head`, the commit its handoff moves the label over.

    `run` is the local verify run the approval's gate made this tick, where
    one was made: carried in place of the evidence the approval rests on
    where it binds (`_decided`). The decision is requests of its own, so its answer
    stands only while the comment read behind them still carries the evidence
    records it was taken over.

    A carry onto `head` already recorded and still owed -- the claim pointed
    at it, its approval standing -- is the reconciliation's to settle. So the
    answer HOLDS over it rather than taking it for an approval resting on
    evidence that never settled.
    """
    state = reading.state
    owed = _record_state.read_pending_evidence(state)
    if head and _carries.awaits_settlement(state, owed, head) and _rests_on(state, owed):
        log.info(
            "issue=#%d holds the move over %s for the carry its squash recorded, "
            "still owed to the pull request", reading.issue.number, head,
        )
        return SquashEvidence(refused=_OWED)
    current = _settlement.read_current_evidence(state)
    if not head or current is None:
        return SquashEvidence()
    carried = current.binding.target.target_head == head and current.binding.tested_sha != head
    if not _rests_on(state, current):
        return SquashEvidence(refused=_UNCLAIMED) if carried else SquashEvidence()
    decided = _decided(reading, current, head, run)
    if isinstance(decided, _carry_forward.CarryForward):
        return SquashEvidence(carry=decided)
    return SquashEvidence(refused=None if decided.proved else decided, through_a_carry=carried and decided.proved)


def _rests_on(state: _pinned_state.PinnedState, current: CurrentEvidence | PendingEvidence) -> bool:
    """Whether the recorded approval's claim names `current` exactly, and the records still carry it as the latest.

    `current` is the current record, or the carry still owed that the claim
    was pointed at: the latest by the floor it raised, and described by no
    handoff until it settles.

    The verification context is not asked here but by `_decided`, so evidence
    minted under a context that moved is invalidated rather than left current
    for the coverage check to refuse. Anything else -- no claim, a claim on
    other evidence, a later revision spent, a handoff that does not describe
    it -- is evidence this owner does not hold, and is
    `review_coverage._approval_holds`'s to refuse; save evidence carried onto
    the head itself, which answers there only on the approval's word and is
    refused without it (`carried_onto`).
    """
    claim = EvidenceClaim.read(state.get(APPROVED_EVIDENCE))
    named = None if claim is None else (claim.receipt, claim.revision, claim.digest)
    if named != (current.receipt, current.revision, current.content_revision):
        return False
    return not _current.outranked(state, current.revision) and (
        isinstance(current, PendingEvidence) or _current.handoff_describes(state, current)
    )


def _decided(
    reading: _proof.ProofReading,
    current: CurrentEvidence,
    head: str,
    run: _verify_models.VerifyResult | None,
) -> _carry_forward.CarryForward | _evidence_models.ReportEvidence:
    """The carry onto `head` the approval's evidence earns, or the verdict on its answering for `head` already.

    Evidence about another head is put to a carry-forward decision: the approval's
    own local verify run where it binds, else `current`. The run is bound against
    the target `current` answers for -- that head and its review -- so only a
    passing run on that very head binds
    (`verification_local_runs.local_run_evidence`).

    Evidence that answers for `head` only through a carry -- the tested
    commit another one -- is proved whole again
    (`verification_proof.current_evidence_verdict`). Evidence of a run on
    `head` itself was proved with the approval, and only its context is asked
    again.
    """
    binding = current.binding
    if binding.target.target_head != head:
        local = None if run is None else _local_runs.local_run_evidence(run, binding.target)
        if local is None:
            return _carry_forward.carry_forward_decision(reading, head, approved=True)
        return _carry_forward.local_run_decision(reading, *local, head)
    if binding.tested_sha == head:
        verdict = _proof._context_verdict(binding) or _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.PROVED,
        )
    else:
        verdict = _proof.current_evidence_verdict(reading)
    if not verdict.proved:
        log.info(
            "issue=#%d its approval's verification evidence no longer answers "
            "for %s: %s", reading.issue.number, head, verdict.refusal,
        )
    return verdict


def carry_unanswered(state: _pinned_state.PinnedState) -> bool:
    """Whether current evidence carried onto a head it did not run on no longer answers for that head.

    Answering takes the approval's claim naming it exactly as the latest evidence
    (`_rests_on`), whoever recorded the carry, and the review subject it was
    carried for still standing (`verification_current.carry_answers`). Read off
    the pinned comment alone; False where nothing current is carried.
    """
    current = _settlement.read_current_evidence(state)
    if current is None or current.binding.tested_sha == current.binding.target.target_head:
        return False
    return not (_rests_on(state, current) and _current.carry_answers(state))


def _records_the_carry(state: _pinned_state.PinnedState, issue_number: int, carry: _carry_forward.CarryForward) -> bool:
    """Record the carry's transaction and point the approval's claim at it; False, nothing staged, where it could not.

    The claim's record can grow with that (`reused` read as `published`), so it is pointed at the
    transaction on a copy first, and the transaction is recorded onto that
    copy: the room the recorder measures -- the record, the settlement it is
    owed, and the invalidation that settlement has to leave room for -- is
    measured with the claim as it will be written, and nothing is staged where
    the comment would not carry it.
    """
    claim = EvidenceClaim.read(state.get(APPROVED_EVIDENCE))
    pending = _record_state.mint_pending_evidence(
        state, issue_number, carry.binding, carry.commands, carry.copied_from,
    )
    composed = _pinned_state.PinnedState(state_data=dict(state.state_data))
    recorded = claim is not None and pending is not None
    if recorded:
        _approved_evidence.records(composed, replace(
            claim,
            use=EvidenceUse.PUBLISHED,
            receipt=pending.receipt,
            revision=pending.revision,
            digest=pending.content_revision,
            passed=pending.passed,
            covers=_claims.covers_the_configuration(pending.commands),
        ))
        recorded = _record_state.record_pending_evidence(composed, pending)
    if not recorded:
        log.error(
            "issue=#%d could not record the verification evidence its squash "
            "carries onto %s; invalidating it instead", issue_number, carry.target_head,
        )
        return False
    state.state_data = composed.state_data
    return True


def _invalidates(state: _pinned_state.PinnedState) -> bool:
    """Retire the current evidence, the approval it answers for, and the settled squash handoff.

    Only that approval (`verification_carries.retires_its_approval`). The
    approval and the handoff go whether or not the evidence does: a retirement
    the comment has no room for leaves the record standing, and writing the
    approval null and the handoff away only ever shrinks the comment, so
    neither needs room. Whether the evidence was retired. The
    caller writes; every field this stages is one of `INVALIDATES`.
    """
    current = _settlement.read_current_evidence(state)
    if current is not None:
        _carries.retires_its_approval(state, current.binding)
    retired = _settlement.retire_current_evidence(state)
    _late_handoffs.clear_settled_handoff(state)
    return retired
