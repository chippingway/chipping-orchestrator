# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Everything a piece of verification evidence has to prove before it is current.

Nothing here is inferred from an absence. The publication is proved ahead of
the rest of a whole proof, through the report domain's own reading
(`report_publication_evidence`), since an ENDED pull request is the answer
whatever else could be said about it. The readings both whole
proofs share behind it, and their order, are `rest_verdict`'s.

The verdicts are the report transaction's own (`report_evidence_models`), and
they mean the same here. What is proved, and what each refusal leaves, are in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction").

`configured_context_revision` is the context both witnesses are held to: the
configured `VERIFY_COMMANDS` and `VERIFY_TIMEOUT`, minted by the verify
runner's own model. A reviewer runs what it runs, but what the repository
REQUIRES verification to be is that configuration, so evidence recorded under
another one -- including an empty one -- is not current once it moves.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator import config
from orchestrator.git.verification import models as _verify_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_evidence_models as _evidence_models,
    report_publication_evidence as _publication,
    report_settlement_state as _report_settlement,
    verification_current as _current,
    verification_records as _records,
    verification_settlement_state as _settlement,
    verification_subject as _subject,
    verification_world as _world,
)
from orchestrator.workflow.engine.review_subjects import ReviewReport, ReviewSubject
from orchestrator.workflow.engine.stage_targets import _VALIDATING_REVIEW_REPORT_OWNER


def configured_context_revision() -> str:
    """The verification context configured now, as the verify runner mints it."""
    return _verify_models._context_revision(
        tuple(config.VERIFY_COMMANDS), config.VERIFY_TIMEOUT,
    )


@dataclass(frozen=True)
class ProofReading:
    """The client, repository, issue, and pinned comment one proof reads.

    `anchored` is the standing auto-rebase attempt's own proof of the head a
    transaction its finish settles answers for, asked behind every other
    reading of the whole proof, and `rests_on` the records that attempt is
    pinned as, which every guarded write answering the transaction but a ledger
    entry attempted alone is decided on beside the evidence's own bound records
    (`verification_durable.guarded`) -- so an attempt that no longer reads as that finish holds it refuses the
    post, the settlement, and any retirement rather than being adopted by
    them. Neither is set for any reading but that finish's. `observed`, where
    a finish hands one, collects the refusals of the binding the answer hands
    it (`observes`), a bound record read moved among them, so a movement
    read once and put back before anything reads the comment again is still
    the movement it was.
    """

    gh: GitHubClient
    spec: config.RepoSpec
    issue: Issue
    state: PinnedState
    anchored: Callable[[], _evidence_models.ReportEvidence | None] | None = None
    rests_on: tuple[str, ...] = ()
    observed: list[_evidence_models.ReportEvidence] | None = None

    def anchor_verdict(self) -> _evidence_models.ReportEvidence | None:
        """What the anchored proof refuses, or None -- where it proves, or where no anchor stands over this reading."""
        return None if self.anchored is None else self.anchored()

    def observes(self, refused: _evidence_models.ReportEvidence | None) -> None:
        """Keep `refused` -- a refusal of the binding this reading's answer read -- where the caller collects them."""
        if self.observed is not None and refused is not None:
            self.observed.append(refused)


def rest_verdict(
    reading: ProofReading,
    binding: _records.EvidenceBinding,
    found: _evidence_models.ReportEvidence,
) -> _evidence_models.ReportEvidence:
    """Everything behind the publication reading `found`, which is handed back.

    `found` is the one reading that cannot be repeated without changing what
    is being proved, so a caller that had to see it first hands it on here and
    the proved pull request is what comes back on success. The context and the
    recorded subject come first, since they cost no request, then the branch and
    the objects, then the report at its location, then the requirements, which
    cost the comment walk the drift owner already makes, and the anchor a caller
    holds the binding to last (`ProofReading.anchored`).
    """
    if not found.proved:
        return found
    refused = _context_verdict(binding) or _subject.subject_verdict(reading.state, binding)
    if refused is None:
        refused = _world.world_verdict(reading.spec, reading.issue, binding)
    if refused is None:
        refused = _subject.report_verdict(reading.gh, reading.state, binding.target)
    if refused is None:
        refused = _subject.requirements_verdict(
            reading.issue, reading.state, binding.target.publication.requirements_revision,
        ) or reading.anchor_verdict()
    return found if refused is None else refused


def recorded_verdict(
    state: PinnedState, binding: _records.EvidenceBinding,
) -> _evidence_models.ReportEvidence | None:
    """Refuse `binding` on the review and report records `state` carries alone, or None.

    Each refusal is one the whole proof makes too, taken with no request at
    all: the recorded subject, then the settled report pair as a reviewer's
    reader judges it before it reads anything
    (`stages/validating/review_report._settled_refusal`), then the subject
    naming that report's revision and digest, and last
    `verification_subject._handing_refusal`. So a caller whose proof stopped
    at a reading nobody could take still hears what the records say moved.
    """
    refused = _subject.subject_verdict(state, binding)
    if refused is not None:
        return refused
    target = binding.target
    current = _report_settlement.read_current_report(state)
    refusal = importlib.import_module(_VALIDATING_REVIEW_REPORT_OWNER)._settled_refusal(
        state, current, target.publication.pr_number,
    )
    if not refusal and target.subject_identity != (
        target.publication.pr_number, current.report_revision, current.content_revision,
    ):
        refusal = "the review subject is not about the report this issue records as settled"
    if not refusal:
        refusal = _subject._handing_refusal(state, ReviewSubject(
            pr_number=target.publication.pr_number,
            commit=target.subject_commit,
            requirements_revision=target.subject_requirements,
            # What the settled report says it is about; its words are the
            # re-read's to prove, and no rule here reads them.
            report=ReviewReport(
                text="",
                report_revision=current.report_revision,
                content_revision=current.content_revision,
                source_sha=current.subject.source_sha,
                requirements_revision=current.subject.requirements_revision,
                location=current.location,
            ),
        ))
    if not refusal:
        return None
    return _evidence_models.ReportEvidence(_evidence_models.ReportEvidenceVerdict.DEFER, refusal)


def binding_verdict(
    reading: ProofReading,
    binding: _records.EvidenceBinding,
    ahead: Callable[[object], _evidence_models.ReportEvidence | None] | None = None,
) -> _evidence_models.ReportEvidence:
    """The whole proof of `binding`: the publication, then everything behind it.

    `ahead` is a caller's own reading of the pull request the proof read,
    asked between that reading and the rest, so every reading the rest takes
    -- the requirements' comment walk and the anchor's own proof among them --
    lies behind its request, save what `reading` already holds: the title and
    body of its issue, and the pinned records. A refusal of its own is the verdict.
    """
    found = _publication.subject_verdict(reading.gh, binding.target.publication)
    if found.proved and ahead is not None:
        found = ahead(found.pull_request) or found
    return rest_verdict(reading, binding, found)


def current_evidence_verdict(
    reading: ProofReading,
    ahead: Callable[[object], _evidence_models.ReportEvidence | None] | None = None,
) -> _evidence_models.ReportEvidence:
    """Prove the current evidence still stands and is still published, or refuse it.

    For a reader about to rely on the current record: a head, a context, a
    report, a review subject, or requirements can each move after the
    settlement, and the artifact can be deleted or edited, and the record alone
    sees none of it. So behind the pull request that record is held to
    `verification_current.publication_verdict`, and then to the rest of the
    proof (`rest_verdict`). An
    issue with no current evidence defers, since nothing on this road can
    produce some.

    `ahead` is a caller's own reading of the pull request the proof read, as
    `binding_verdict` takes one, asked behind the publication and ahead of the
    rest.
    """
    current = _settlement.read_current_evidence(reading.state)
    if current is None:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "this issue records no current verification evidence",
        )
    found = _publication.subject_verdict(reading.gh, current.binding.target.publication)
    if not found.proved:
        return found
    unpublished = _current.publication_verdict(
        reading.gh, reading.state, current, found.pull_request,
    )
    if unpublished is None and ahead is not None:
        unpublished = ahead(found.pull_request)
    return unpublished or rest_verdict(reading, current.binding, found)


def _context_verdict(
    binding: _records.EvidenceBinding,
) -> _evidence_models.ReportEvidence | None:
    """Refuse evidence recorded under another verification context, or None."""
    if binding.context_revision == configured_context_revision():
        return None
    return _evidence_models.ReportEvidence(
        _evidence_models.ReportEvidenceVerdict.DEFER,
        "the verification configuration moved since the evidence was recorded",
    )
