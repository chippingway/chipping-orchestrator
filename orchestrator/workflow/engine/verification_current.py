# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the current evidence record is still the evidence the pull request carries.

The record says what a settlement put on the pull request once; only a fresh
reading of the exact comment it recorded says the pull request still carries
it. So the record has to be the LATEST evidence this issue recorded
(`outranked`), the handoff has to describe it, and the artifact re-read at
that comment has to be the one it records.

The HANDOFF has to describe the current record: the same receipt, pull
request, revision, and head. A settlement writes the two in one write, so a
current record the handoff does not describe is one of them replaced by
something other than a settlement, and neither says which evidence is the
latest.

Every refusal DEFERS, since what answers it is newer evidence settling or
fresh evidence rather than a retry; a thread nobody could read HOLDS. Who
relies on current evidence, and what holds a carry to the evidence it copied,
are in `docs/state-machine.md#pinned-state` ("The verification-evidence
transaction").
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    report_evidence_models as _evidence_models,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
    verification_subject as _subject,
)


def publication_verdict(
    gh: GitHubClient,
    state: PinnedState,
    current: _records.CurrentEvidence,
    pull_request: Any,
) -> _evidence_models.ReportEvidence | None:
    """Refuse current evidence that is not the latest, or its handoff or artifact no longer vouches for, or None.

    `pull_request` is the one the caller proved open and standing on the head
    it is asking about, so the thread read is that pull request's.
    """
    return settled_artifact(gh, state, current, pull_request)[0]


def settled_artifact(
    gh: GitHubClient,
    state: PinnedState,
    current: _records.CurrentEvidence,
    pull_request: Any,
) -> tuple[_evidence_models.ReportEvidence | None, Any]:
    """`publication_verdict`'s answer, and the artifact it re-read where that answer is None.

    For a carry-forward, which publishes the transcript the settled artifact
    carries again: taken from the very reading that proved the artifact is
    still the one that settled, rather than from a second one that could
    find it edited.
    """
    if outranked(state, current.revision):
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "verification evidence newer than the current record is recorded",
        ), None
    if not handoff_describes(state, current):
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the evidence handoff does not describe the current evidence",
        ), None
    presence, found = gh.reread_verification_artifact(pull_request, current.comment_id)
    if presence is ReportPresence.UNCONFIRMED:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.HOLD,
            "the current evidence's artifact could not be re-read",
        ), None
    if presence is not ReportPresence.PRESENT or not _is_the_settled_artifact(found, current):
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the current evidence's artifact is gone or no longer the one that settled",
        ), None
    return None, found


def copied_source_verdict(
    gh: GitHubClient,
    state: PinnedState,
    pending: _records.PendingEvidence,
    pull_request: Any,
) -> _evidence_models.ReportEvidence | None:
    """Refuse a carry whose copied source no longer says what it copied, or None.

    None for a transaction that copied nothing. Otherwise the evidence it
    names has to still be the current record, and that record's artifact,
    re-read on the proved `pull_request`, has to still be the one that
    settled and carry exactly the commands the carry copied. Not asked
    whether it is the latest: the carry outranks it from the moment it is
    recorded.
    """
    if pending.copied_from is None:
        return None
    current = _settlement.read_current_evidence(state)
    if current is None or current.receipt != pending.copied_from:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the evidence the carry copied is no longer the current evidence",
        )
    presence, found = gh.reread_verification_artifact(pull_request, current.comment_id)
    if presence is ReportPresence.UNCONFIRMED:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.HOLD,
            "the artifact the carry copied could not be re-read",
        )
    if presence is ReportPresence.PRESENT and _is_the_settled_artifact(found, current) and (
        found.commands == pending.commands
    ):
        return None
    return _evidence_models.ReportEvidence(
        _evidence_models.ReportEvidenceVerdict.DEFER,
        "the artifact the carry copied is gone or no longer carries what it copied",
    )


def carry_answers(state: PinnedState) -> bool:
    """Whether current evidence carried onto a head it did not run on still answers for the review it was carried for.

    True where nothing current is carried. Otherwise the review subject the
    carry is bound to has to stand as the evidence records accept one
    (`verification_subject.subject_verdict`).
    """
    current = _settlement.read_current_evidence(state)
    if current is None or current.binding.tested_sha == current.binding.target.target_head:
        return True
    return _subject.subject_verdict(state, current.binding) is None


def outranked(state: PinnedState, revision: int) -> bool:
    """Whether this issue spent a revision past `revision`, or nobody can say.

    Read off the revision floor every record raises in its own write
    (`verification_record_state`), so a transaction recorded past it and since
    dropped still counts: evidence at `revision` is no longer the latest this
    issue recorded, and where nobody can say what was spent, nobody can say it
    is.
    """
    latest = _record_state._latest_revision(state)
    return latest is None or latest > revision


def handoff_describes(state: PinnedState, current: _records.CurrentEvidence) -> bool:
    """Whether the recorded handoff is the one the current record's settlement wrote."""
    handoff = _settlement.read_evidence_handoff(state)
    return handoff is not None and (
        handoff.receipt,
        handoff.pr_number,
        handoff.revision,
        handoff.target_head,
    ) == (
        current.receipt,
        current.binding.target.publication.pr_number,
        current.revision,
        current.binding.target.target_head,
    )


def _is_the_settled_artifact(found: Any, current: _records.CurrentEvidence) -> bool:
    """Whether an artifact re-read is exactly the one `current` records.

    The record keeps no commands, so the transaction it settled from is rebuilt
    with the commands the artifact carries and held to all of it: that
    transaction's artifact has to BE the one found -- identity and commands --
    and its evidence digest and its pass flag have to be the ones recorded.
    What the artifact does not name, the branch and the report revision and
    digest, is the proof's to hold (`verification_proof`).
    """
    settled_from = _records.PendingEvidence(
        receipt=current.receipt,
        revision=current.revision,
        binding=current.binding,
        commands=found.commands,
    )
    return (
        settled_from.artifact == found
        and settled_from.content_revision == current.content_revision
        and settled_from.passed == current.passed
    )
