# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a recorded final-documentation completion, and the verification status it records, still prove.

The completion (`final_docs_records`) is a claim, and nothing in it is taken
on its word: every link it names is proved again here, on the reading the
caller hands (`verification_proof.ProofReading`). Each is proved apart, so no
proof of one is read as a proof of another -- above all, the approval stays a
proof about the commit the reviewer was handed, never about the docs commit,
and evidence stays a proof about the commit its checks ran on. What each link
has to be is "Pinned state" at `docs/state-machine.md#pinned-state`.

The verdicts are the evidence proof's own (`report_evidence_models`). No proof
here writes to GitHub or the pinned state; what a refusal means for the issue
is the caller's.
"""
from __future__ import annotations

import importlib

from orchestrator import config
from orchestrator.git.verification import objects as _verification_objects
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    final_docs_records as _final_docs,
    report_delivery as _report_delivery,
    report_publication_evidence as _publication,
    report_remote_evidence as _remote,
    report_settlement_state as _report_settlement,
    report_squash_lineage as _lineage,
    verification_settlement_state as _settlement,
    verification_subject as _subject,
)
from orchestrator.workflow.engine.final_docs_claims import claim_refusal, claimed_artifact_refusal
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.review_subjects import ReviewSubject
from orchestrator.workflow.engine.stage_targets import (
    _VALIDATING_APPROVED_EVIDENCE_OWNER,
    _VALIDATING_REVIEW_COVERAGE_OWNER,
)
from orchestrator.workflow.engine.verification_proof import ProofReading, current_evidence_verdict

_DEFER = ReportEvidenceVerdict.DEFER

_HOLD = ReportEvidenceVerdict.HOLD

_UNRECORDED = ReportEvidence(_DEFER, "no readable final-documentation completion is recorded")

_UNAPPROVED = ReportEvidence(
    _DEFER, "the approval the final-documentation completion followed is no longer the one this issue records",
)

_OWED = ReportEvidence(_DEFER, "a developer report the approved review would describe is still owed")

_UNREPORTED = ReportEvidence(
    _DEFER, "the settled developer report is not the one the approval covers, about the commit it approved",
)

_CONFIGURED = ReportEvidence(_DEFER, "verification is configured now, and the final head carries none")

_UNNAMED = ReportEvidence(
    _DEFER, "the evidence the final head's verification rests on is not this issue's current evidence",
)

_UNBOUND = ReportEvidence(
    _DEFER, "the current evidence does not answer for the final head over the approved review as recorded",
)

_UNREAD_ARTIFACT = ReportEvidence(
    _HOLD, "the final head's evidence artifact could not be re-read for what it passed",
)

_MOVED_REQUIREMENTS = ReportEvidence(
    _DEFER, "the issue's requirements moved past the approval the completion followed, read afresh behind its reads",
)

_UNREAD_REQUIREMENTS = ReportEvidence(
    _HOLD, "the issue could not be read afresh for its requirements behind the completion's artifacts",
)

_NO_CHECKOUT = ReportEvidence(_DEFER, "the checkout the final head is read in is not on this host")

_UNDESCENDED = ReportEvidence(
    _DEFER, "the final head does not descend from the head the docs pass was entered on",
)

_UNREAD_DESCENT = ReportEvidence(
    _HOLD, "whether the final head descends from the head the docs pass was entered on could not be read",
)


def final_docs_verdict(reading: ProofReading) -> ReportEvidence:
    """Prove the completion `reading.state` records, every link apart; PROVED carries the pull request read.

    The pinned records first, then the verification's requests -- every
    artifact re-read behind the pull request's reading and ahead of the
    branch's and the report's, and the requirements over the issue read afresh
    behind them (`_ahead_refusal`) -- then the lineage in this host's checkout.
    """
    final = _final_docs.read_final_docs(reading.state)
    if final is None:
        return _UNRECORDED
    refused = _recorded_refusal(reading, final)
    if refused is not None:
        return refused
    if final.evidence is None:
        found = _unverified_verdict(reading, final)
    else:
        found = current_evidence_verdict(
            reading, lambda pull_request: _ahead_refusal(reading, final, pull_request),
        )
    if not found.proved:
        return found
    return _lineage_verdict(reading, final) or found


def _recorded_refusal(reading: ProofReading, final: _final_docs.FinalDocs) -> ReportEvidence | None:
    """Refuse what the pinned comment and the configuration say moved under `final`, or None.

    The approval and the pull request, a report owed, and the settled report
    the approval covers -- its revision, digest, and the commit it is about --
    then the verification (`_named_refusal`), and the evidence the approval's
    own claim names (`final_docs_claims.claim_refusal`).
    """
    state = reading.state
    if not final.follows(state):
        return _UNAPPROVED
    if _report_delivery.owes_a_report(state):
        return _OWED
    report = _report_settlement.read_current_report(state)
    approved = (*ReviewSubject.identity_recorded_in(final.approved), final.approved_commit)
    if report is None or approved != (
        report.subject.pr_number, report.report_revision, report.content_revision, report.subject.source_sha,
    ):
        return _UNREPORTED
    return _named_refusal(state, final) or claim_refusal(state, final)


def _named_refusal(state: PinnedState, final: _final_docs.FinalDocs) -> ReportEvidence | None:
    """Refuse a verification the pinned comment or the configuration no longer bears out, or None.

    An empty configuration for a completion resting on no evidence; and
    otherwise the current evidence, named exactly and bound as the completion
    says -- the run of the final head for EXECUTED, the approval's own
    evidence of the unchanged head for RETAINED -- to exactly what evidence
    of the final head answers for (`FinalDocs.final_target`).
    """
    if final.evidence is None:
        return _CONFIGURED if config.VERIFY_COMMANDS else None
    current = _settlement.read_current_evidence(state)
    if not final.evidence.names(current):
        return _UNNAMED
    if final.verification is _final_docs.FinalVerification.EXECUTED:
        bound = _final_docs.answers_for(state, current.binding)
    else:
        bound = current.binding.target == final.final_target(state)
    return None if bound else _UNBOUND


def _ahead_refusal(
    reading: ProofReading, final: _final_docs.FinalDocs, pull_request: object,
) -> ReportEvidence | None:
    """Refuse or hold `final` on what is asked between the pull request's reading and the rest; or None.

    `pull_request` is the one the verification read open on the final head.
    Every artifact the completion rests on is re-read on it
    (`_artifacts_refusal`), and behind them the issue is read afresh, its
    requirements still the revision the approval was given and the one the
    drift baseline holds (`stages/validating/review_coverage._requirements_stand`,
    resolved when called): the issue in hand was read before any of these
    requests, and its title and body say nothing of an edit landing during
    them.
    """
    refused = _artifacts_refusal(reading, final, pull_request)
    if refused is not None:
        return refused
    stands = importlib.import_module(_VALIDATING_REVIEW_COVERAGE_OWNER)._requirements_stand(
        reading.gh, reading.issue, reading.state,
    )
    if stands is None:
        return _UNREAD_REQUIREMENTS
    return None if stands else _MOVED_REQUIREMENTS


def _artifacts_refusal(
    reading: ProofReading, final: _final_docs.FinalDocs, pull_request: object,
) -> ReportEvidence | None:
    """Refuse or hold `final` on every artifact it rests on, re-read on `pull_request`; or None.

    The named evidence's first, where the verification rests on some: it has
    to pass as an approval's must, so one nobody could read holds, and one
    failing, short of a configured command, or no longer the one that settled
    refuses. Then the evidence the approval's claim names, still standing
    (`final_docs_claims.claimed_artifact_refusal`).
    """
    if final.evidence is not None:
        owner = importlib.import_module(_VALIDATING_APPROVED_EVIDENCE_OWNER)
        refused = owner._artifact_refusal(
            reading.gh, pull_request, _settlement.read_current_evidence(reading.state),
        )
        if refused is None:
            return _UNREAD_ARTIFACT
        if refused:
            return ReportEvidence(_DEFER, refused)
    return claimed_artifact_refusal(reading.gh, reading.state, final, pull_request)


def _unverified_verdict(reading: ProofReading, final: _final_docs.FinalDocs) -> ReportEvidence:
    """Prove the final head of a completion resting on no evidence, over the approved review; PROVED, or a refusal.

    The publication first and the checkout, then the claimed evidence's
    artifact on that pull request and the requirements over the issue read
    afresh behind it (`_ahead_refusal`), then the branch, the settled report
    against the approved review (`verification_subject.report_verdict`), and the requirements
    over the thread as it stands: the parts of the evidence proof no run is
    needed for.
    """
    target = final.final_target(reading.state)
    found = _publication.subject_verdict(reading.gh, target.publication)
    if not found.proved:
        return found
    if not _worktree_paths._worktree_path(reading.spec, reading.issue.number).exists():
        return _NO_CHECKOUT
    refused = _ahead_refusal(reading, final, found.pull_request) or _remote.subject_remote_verdict(
        reading.spec, reading.issue, target.publication,
    )
    if refused is None:
        refused = _subject.report_verdict(reading.gh, reading.state, target)
    if refused is None:
        refused = _subject.requirements_verdict(
            reading.issue, reading.state, target.publication.requirements_revision,
        )
    return refused or found


def _lineage_verdict(reading: ProofReading, final: _final_docs.FinalDocs) -> ReportEvidence | None:
    """Refuse or hold an entry head not linked to the approved commit, or a final head not descended from it."""
    if final.entry_head != final.approved_commit:
        squashed = _lineage.squash_verdict(
            reading.spec, reading.issue.number, reading.state, final.entry_head, final.approved,
        )
        if not squashed.proved:
            return squashed
    if final.final_head == final.entry_head:
        return None
    worktree = _worktree_paths._worktree_path(reading.spec, reading.issue.number)
    if not worktree.exists():
        return _NO_CHECKOUT
    descends = _verification_objects._descends(worktree, final.entry_head, final.final_head)
    if descends is None:
        return _UNREAD_DESCENT
    return None if descends else _UNDESCENDED
