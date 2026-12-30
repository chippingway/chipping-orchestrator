# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The evidence an approval's own claim names, as a final-documentation completion relies on it.

A completion follows one approval and never rewrites its claim
(`review_approved_evidence`), so it is held to that claim and to the evidence
it names, apart from whatever verifies the final head: on the pinned comment
first (`claim_refusal`), then on the pull request the verification read
(`claimed_artifact_refusal`). The claim's digest pins the transcript to the
one the claim's coverage was read off. A RETAINED completion's claimed record
is the retained transaction, whose subject, context, and artifact the
verification proof holds itself, so they are not asked here.

Which record each verification leaves the claim naming, and what that record
is held to, is "Pinned state" at `docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

import importlib
from typing import Any

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    final_docs_records as _final_docs,
    verification_current as _current,
    verification_records as _records,
    verification_settlement_state as _settlement,
    verification_subject as _subject,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.stage_targets import (
    _VALIDATING_APPROVED_EVIDENCE_OWNER,
    _VALIDATING_REVIEW_VERDICTS_OWNER,
)
from orchestrator.workflow.engine.verification_proof import configured_context_revision

# An evidence record a claim may name: the current one, or one in history.
_Kept = _records.CurrentEvidence | _records.HistoricalEvidence

_UNCLAIMED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the approval's evidence claim does not read, pass, and name the evidence it rests on for the entry head "
    "on the settled report's publication",
)

_RECONFIGURED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the evidence the approval's claim names was recorded under another verification configuration than now",
)

_INTERVENED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "evidence was recorded between the evidence the approval's claim names and the run of the final head",
)

_UNREAD = ReportEvidence(
    ReportEvidenceVerdict.HOLD, "the artifact of the evidence the approval's claim names could not be re-read",
)

_UNSHOWN = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the artifact of the evidence the approval's claim names is gone or no longer the one that settled",
)


def claim_refusal(state: PinnedState, final: _final_docs.FinalDocs) -> ReportEvidence | None:
    """Refuse `final` where the approval's claim names no evidence it rests on, or its subject moved; or None.

    The record the claim names (`claimed_evidence`), then the evidence proof's
    own subject guard over it (`verification_subject.subject_verdict`), which
    RETAINED meets in the verification proof instead.
    """
    claimed = claimed_evidence(state, final)
    if claimed is None:
        return _UNCLAIMED
    if final.verification is _final_docs.FinalVerification.RETAINED:
        return None
    return _subject.subject_verdict(state, claimed.binding)


def claimed_artifact_refusal(
    gh: GitHubClient, state: PinnedState, final: _final_docs.FinalDocs, pull_request: Any,
) -> ReportEvidence | None:
    """Refuse or hold `final` over the claimed evidence's context and standing, re-read on `pull_request`; or None.

    `pull_request` is the one the proof read open on the final head. Evidence
    recorded under another configuration is refused before its artifact is
    read: the claim's word that every configured command was covered means
    nothing once the configuration moves. Neither is asked of RETAINED here.
    """
    claimed = claimed_evidence(state, final)
    if claimed is None:
        return _UNCLAIMED
    if final.verification is _final_docs.FinalVerification.RETAINED:
        return None
    if claimed.binding.context_revision != configured_context_revision():
        return _RECONFIGURED
    return _standing_refusal(gh, state, final, pull_request, claimed)


def claimed_evidence(state: PinnedState, final: _final_docs.FinalDocs) -> _Kept | None:
    """The evidence record the approval's claim names for `final`'s entry head over its approval, or None.

    The claim read whole, passing and covering (`_passing_claim`); the record
    named exactly, passing, and bound to exactly what the evidence the
    approval rests on answers for (`FinalDocs.entry_target`) -- superseded
    into history under EXECUTED, the current record otherwise.
    """
    claim = _passing_claim(state)
    entry = final.entry_target(state)
    if claim is None or entry is None:
        return None
    kept = [_settlement.read_current_evidence(state)]
    if final.verification is _final_docs.FinalVerification.EXECUTED:
        history = _settlement.read_evidence_history(state) or ()
        kept = [record for record in history if record.retired is _records.Retirement.SUPERSEDED]
    named = (claim.receipt, claim.revision, claim.digest)
    return next((record for record in kept if _rests_on(record, named, entry)), None)


def _passing_claim(state: PinnedState) -> Any:
    """The evidence claim the approval is recorded beside, read whole through its own owner, or None.

    None too for a claim that does not say its evidence passed and covered
    the configuration, which no approval is recorded over.
    """
    owner = importlib.import_module(_VALIDATING_APPROVED_EVIDENCE_OWNER)
    claim = importlib.import_module(_VALIDATING_REVIEW_VERDICTS_OWNER).EvidenceClaim.read(
        state.get(owner.APPROVED_EVIDENCE),
    )
    if claim is None or not (claim.passed and claim.covers):
        return None
    return claim


def _standing_refusal(
    gh: GitHubClient, state: PinnedState, final: _final_docs.FinalDocs, pull_request: Any, claimed: _Kept,
) -> ReportEvidence | None:
    """Refuse or hold `claimed` where it no longer stands as the evidence the approval was given; or None.

    Under UNCONFIGURED it is the current record, held to the publication guards
    current evidence is (`verification_current.publication_verdict`). Under EXECUTED
    the run of the final head is the one revision past it, and its artifact
    is re-read here.
    """
    if final.verification is _final_docs.FinalVerification.UNCONFIGURED:
        return _current.publication_verdict(gh, state, claimed, pull_request)
    if final.evidence is None or final.evidence.revision != claimed.revision + 1:
        return _INTERVENED
    presence, found = gh.reread_verification_artifact(pull_request, claimed.comment_id)
    if presence is ReportPresence.UNCONFIRMED:
        return _UNREAD
    if presence is not ReportPresence.PRESENT or not _current._is_the_settled_artifact(found, claimed):
        return _UNSHOWN
    return None


def _rests_on(record: _Kept | None, named: tuple, entry: _records.EvidenceTarget) -> bool:
    """Whether `record` is the passing evidence `named` -- receipt, revision, digest -- bound to exactly `entry`.

    The whole target the evidence was recorded for (`FinalDocs.entry_target`).
    Its artifact names neither the branch nor the report, so re-reading it
    cannot refuse a record moved onto another of either.
    """
    if record is None or not record.passed:
        return False
    if (record.receipt, record.revision, record.content_revision) != named:
        return False
    return record.binding.target == entry
