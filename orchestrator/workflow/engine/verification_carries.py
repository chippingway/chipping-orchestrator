# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A carry refused, put to abandonment with the approval it was recorded for.

A carry is a transaction carrying a run onto a head it did not run on
(`verification_carry_forward`): its tested commit is another than the head it
answers for.

Which approval a run was recorded for is this owner's rule for a settled carry
(`retires_its_approval`) and for one still owed (`awaits_settlement`) too. Who
records a carry, which refusals abandon one and why, and what that writes are in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").
"""
from __future__ import annotations

import logging

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    review_subjects as _review_subjects,
    verification_durable as _durable,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.verification_proof import ProofReading

log = logging.getLogger("orchestrator.workflow")

# What abandoning a transaction may write: the record, the history it goes
# into, and the approval a carry takes with it.
ABANDONS = (
    _pinned_keys.VERIFICATION_EVIDENCE_PENDING,
    _records.EVIDENCE_HISTORY,
    _review_subjects.APPROVED_SUBJECT,
)


def is_carry(pending: _records.PendingEvidence | None) -> bool:
    """Whether `pending` carries a run onto a head it did not run on."""
    return pending is not None and pending.binding.tested_sha != pending.binding.target.target_head


def abandons_on_refusal(pending: _records.PendingEvidence | None, *, anchored: bool) -> bool:
    """Whether a refusal of `pending` short of a reading nobody could take puts it to abandonment.

    A carry's, for the reason the docs section the module links gives; and any transaction a
    landed base rewrite's finish settles while its auto-rebase anchor stands
    (`anchored`, `verification_proof.ProofReading.anchored`), a fresh run
    included, for the reason `rewrite_finish_settlement` gives.
    """
    return anchored or is_carry(pending)


def abandons(state: PinnedState, pending: _records.PendingEvidence | None) -> bool:
    """Abandon the transaction `state` records, retiring the approval a carry was recorded for; whether it went.

    Only the transaction the comment still records, and its entry only where
    the comment can carry it (`verification_settlement_state.retire_pending_evidence`).
    A carry's approval (`retires_its_approval`) goes whether or not the
    entry fits: writing the subject null only shrinks the comment, so the
    refusal persists while a carry with no room to be abandoned stays owed,
    for the next tick to abandon once there is. The caller commits, False
    included, since the approval may have gone all the same; every field this
    stages is one of `ABANDONS`.
    """
    if _record_state.read_pending_evidence(state) != pending:
        return False
    if is_carry(pending):
        retires_its_approval(state, pending.binding)
    return _settlement.retire_pending_evidence(state, pending)


def awaits_settlement(state: PinnedState, pending: _records.PendingEvidence | None, head: str) -> bool:
    """Whether `pending` is a carry onto `head` still owed for the approval it was recorded for.

    While that approval stands, the move it was recorded for waits on the
    carry; one retired, or replaced by another road's, moves nothing over it.
    """
    if not is_carry(pending) or pending.binding.target.target_head != head:
        return False
    return _is_its_approval(state, pending.binding)


def retires_its_approval(state: PinnedState, binding: _records.EvidenceBinding) -> None:
    """Write the approval null where it is the one `binding` answers for, and leave any other.

    The approval a run was recorded for is the very subject it answers for,
    so an approval another road recorded in its place, of another subject, is
    not this evidence's to retire -- whether the evidence goes owed or
    settled.
    """
    if _is_its_approval(state, binding):
        state.set(_review_subjects.APPROVED_SUBJECT, None)


def _is_its_approval(state: PinnedState, binding: _records.EvidenceBinding) -> bool:
    """Whether the approval record is exactly the subject `binding` answers for, as the comment's JSON spells both.

    Compared as a guarded commit compares a field (`pinned_commit_models`): a
    record another road wrote otherwise is that road's.
    """
    recorded = _commit_models.spelled(state.state_data, _review_subjects.APPROVED_SUBJECT)
    return recorded == _commit_models.spelling(binding.target.subject)


def abandons_afresh(reading: ProofReading, pending: _records.PendingEvidence | None) -> bool:
    """Abandon `pending` over the comment `reading` reads afresh, in one guarded commit; True where the tick holds.

    `pending` is the transaction `reading.state` records, or None for a record
    nobody can read, which is dropped with no entry. Staged on the comment
    read afresh and committed guarded by that reading. What holds the tick is
    `verification_durable.durable_comment`'s and `refusal_of`'s to say; a
    refusal that does not hold it leaves the comment as it stands, for the next
    tick to answer what it carries then. A comment with no room for the entry
    keeps the transaction owed too, but takes a carry's approval (`abandons`),
    which is put to the commit all the same.
    """
    issue = reading.issue
    durable, refused = _durable.durable_comment(reading.gh, issue, reading.state, reading.rests_on)
    if refused is None:
        guard = _durable.guarded(durable, ABANDONS, reading.rests_on)
        if not abandons(durable, pending):
            log.error(
                "issue=#%d has no room on its pinned comment to abandon the "
                "verification evidence it owes; leaving it owed", issue.number,
            )
        refused = _durable.lands(reading.gh, issue, reading.state, guard, durable)
    if refused is None:
        return False
    log.info(
        "issue=#%d is not abandoning the verification evidence it owes: %s",
        issue.number, refused.refusal,
    )
    return refused.holds
