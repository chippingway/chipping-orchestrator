# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a final-documentation completion records about the head it completed on, apart from the approval it followed.

The record (`docs_final_provenance`) is additive, and is read whole or not at
all (`FinalDocs.read`): anything a writer here would not spell is a
truncation or a hand edit, and read as a completion it would stand behind a
head nobody can say was documented or verified.

Reading it proves nothing beyond its own shape: whether the head, the
approval, the report, the lineage, and the evidence it names are still what
it says is the final-documentation proof's (`final_docs_proof`). Its members,
why the approval's own records are left alone, and what an EXECUTED one lets a
run of the final head answer for are "Pinned state" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.verification_evidence import EvidenceSource
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import (
    final_docs_keys as _keys,
    record_round_trips as _round_trips,
    report_record_keys as _report_keys,
    report_settlement_state as _report_settlement,
    verification_records as _records,
)
from orchestrator.workflow.engine.review_subjects import APPROVED_SUBJECT, ReviewSubject

_MEMBERS = frozenset((
    _keys.APPROVED, _keys.ENTRY_HEAD, _keys.FINAL_HEAD, _keys.VERIFICATION, _keys.EVIDENCE,
))

_EVIDENCE_MEMBERS = frozenset((_report_keys.RECEIPT, _report_keys.REVISION))


class FinalVerification(StrEnum):
    """How the head a final docs pass completed on is verified."""

    RETAINED = "retained"
    EXECUTED = "executed"
    UNCONFIGURED = "unconfigured"


# Every verification spelled as the record writes it, as a tuple so a value
# nothing hashes -- a hand edit's list or object -- is compared rather than hashed.
_VERIFICATIONS = tuple(member.value for member in FinalVerification)


@dataclass(frozen=True)
class FinalEvidence:
    """The transaction a final head's verification rests on, by its receipt and revision."""

    receipt: str
    revision: int

    @classmethod
    def read(cls, recorded: object) -> FinalEvidence | None:
        """The transaction `recorded` names, or None unless it is spelled as its revision's receipt."""
        if not isinstance(recorded, dict) or set(recorded) != _EVIDENCE_MEMBERS:
            return None
        receipt = recorded[_report_keys.RECEIPT]
        revision = _pinned_values.as_recorded_number(recorded[_report_keys.REVISION])
        if not isinstance(receipt, str) or revision is None:
            return None
        if not _records.PendingEvidence.receipt_names(receipt, revision):
            return None
        return cls(receipt=receipt, revision=revision)

    def names(self, record: _records.CurrentEvidence | _records.HistoricalEvidence | None) -> bool:
        """Whether `record` is this transaction: the same receipt and revision."""
        if record is None:
            return False
        return (record.receipt, record.revision) == (self.receipt, self.revision)


@dataclass(frozen=True)
class FinalDocs:
    """One final-documentation completion, every member read as its writer spells it."""

    approved: dict
    entry_head: str
    final_head: str
    verification: FinalVerification
    evidence: FinalEvidence | None = None

    @property
    def approved_commit(self) -> str | None:
        """The commit the approved subject is about, or None where it will not read."""
        return ReviewSubject.commit_recorded_in(self.approved)

    def follows(self, state: PinnedState) -> bool:
        """Whether `state` still records the approval this completion followed, on the pull request it pins.

        The approval `state` records is read whole first (`_approval_in`).
        """
        if self.approved != _approval_in(state):
            return False
        pinned = _pinned_values.as_identity(state.get(_pinned_keys.PR_NUMBER))
        identity = ReviewSubject.identity_recorded_in(self.approved) or (None,)
        return pinned is not None and pinned == identity[0]

    def final_target(self, state: PinnedState) -> _records.EvidenceTarget | None:
        """What evidence of the final head answers for, or None where `state` carries no settled report that reads.

        The approved review, on the settled report's publication -- its
        repository, pull request, and branch -- moved to the final head and
        the requirements that review was given.
        """
        settled = _report_settlement.read_current_report(state)
        requirements = ReviewSubject.requirements_recorded_in(self.approved)
        if settled is None or requirements is None:
            return None
        publication = replace(settled.subject, source_sha=self.final_head, requirements_revision=requirements)
        return _records.EvidenceTarget(publication, self.approved)

    def entry_target(self, state: PinnedState) -> _records.EvidenceTarget | None:
        """What the evidence the approval rests on answers for, or None where `final_target` answers None.

        The same approved review on the same publication as `final_target`,
        at the head the pass was entered on: the approved commit, or the
        squash an approval's carry answers for.
        """
        target = self.final_target(state)
        if target is None:
            return None
        return replace(target, publication=replace(target.publication, source_sha=self.entry_head))

    def recorded(self) -> dict:
        """The pinned object this completion is written as."""
        evidence = None
        if self.evidence is not None:
            evidence = {_report_keys.RECEIPT: self.evidence.receipt, _report_keys.REVISION: self.evidence.revision}
        return {
            _keys.APPROVED: dict(self.approved),
            _keys.ENTRY_HEAD: self.entry_head,
            _keys.FINAL_HEAD: self.final_head,
            _keys.VERIFICATION: self.verification.value,
            _keys.EVIDENCE: evidence,
        }

    @classmethod
    def read(cls, recorded: object) -> FinalDocs | None:
        """The completion `recorded` holds, read whole, or None.

        The approved subject has to read as one on a pull request with a
        report -- an approval nothing identifies is no approval a completion
        follows -- both heads whole commit ids, and the evidence present
        exactly where the verification rests on some.
        """
        if not isinstance(recorded, dict) or set(recorded) != _MEMBERS:
            return None
        approved = recorded[_keys.APPROVED]
        identity = ReviewSubject.identity_recorded_in(approved)
        verification = recorded[_keys.VERIFICATION]
        if identity is None or None in identity or verification not in _VERIFICATIONS:
            return None
        final = cls(
            approved=dict(approved),
            entry_head=_formats.as_hex(recorded[_keys.ENTRY_HEAD], _formats.COMMIT_LENGTHS) or "",
            final_head=_formats.as_hex(recorded[_keys.FINAL_HEAD], _formats.COMMIT_LENGTHS) or "",
            verification=FinalVerification(verification),
            evidence=FinalEvidence.read(recorded[_keys.EVIDENCE]),
        )
        return final if final._whole(recorded[_keys.EVIDENCE]) else None

    def _whole(self, evidence: object) -> bool:
        """Whether the heads read, are equal exactly for RETAINED, and `evidence` is named exactly where it is owed."""
        unconfigured = self.verification is FinalVerification.UNCONFIGURED
        named = evidence is None if unconfigured else self.evidence is not None
        retained = self.verification is FinalVerification.RETAINED
        return bool(self.entry_head and self.final_head) and named and (
            (self.entry_head == self.final_head) is retained
        )


def read_final_docs(state: PinnedState) -> FinalDocs | None:
    """The final-documentation completion `state` records, or None for none readable."""
    return FinalDocs.read(state.get(_pinned_keys.DOCS_FINAL_PROVENANCE))


def record_final_docs(state: PinnedState, final: FinalDocs) -> bool:
    """Stage `final` on `state`; False, with `state` untouched, where it would not read back whole.

    The caller writes, through a guarded commit owning `DOCS_FINAL_PROVENANCE`.
    """
    trip = _round_trips.round_trips(FinalDocs.recorded, FinalDocs.read, final)
    if not trip:
        return False
    state.set(_pinned_keys.DOCS_FINAL_PROVENANCE, trip.written)
    return True


def answers_for(state: PinnedState, binding: _records.EvidenceBinding) -> bool:
    """Whether the completion `state` records licenses `binding` to answer for the approved subject at its final head.

    Only an EXECUTED completion, only for a run this orchestrator executed
    on exactly the final head it records -- tested there, and bound to
    exactly what a run of that head answers for (`FinalDocs.final_target`),
    so a run moved onto another publication licenses nothing -- and only over
    the approved subject it records, which has to still be the approval this
    issue records, read whole. Read off the pinned comment alone.
    """
    final = read_final_docs(state)
    if final is None or final.verification is not FinalVerification.EXECUTED:
        return False
    return (
        binding.source is EvidenceSource.ORCHESTRATOR_EXECUTED
        and binding.tested_sha == final.final_head
        and binding.target == final.final_target(state)
        and final.approved == _approval_in(state)
    )


def _approval_in(state: PinnedState) -> dict | None:
    """The approved subject `state` records, or None where it does not read whole.

    Read before it is compared: `==` takes a hand edit's `true` for a
    revision of `1`, and `1.0` for it too, and an approval its own reader
    refuses is one no completion follows.
    """
    recorded = state.get(APPROVED_SUBJECT)
    return None if ReviewSubject.identity_recorded_in(recorded) is None else recorded
