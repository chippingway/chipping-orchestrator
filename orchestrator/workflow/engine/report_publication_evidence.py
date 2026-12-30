# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the pull request a report names is the one it may be published onto.

The repository is asked first: the pull request is read out of this one, so a
record naming another would be proved against a pull request that only shares
its number. Then ONE pull request is read, by the number the record froze, and
the code-publication receipt is asked beside it. Why that pull request is not
searched for by its commit, and what its branch, its head, and the receipt have
to say, are in `docs/state-machine.md#pinned-state` ("The developer-report
transaction").
"""
from __future__ import annotations

import logging
from typing import Any

from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_evidence_models as _evidence_models,
    report_records as _records,
)
from orchestrator.workflow.stages.implementing import (
    late_publication_state as _late_publication_state,
    late_receipt_damage as _late_receipt_damage,
)

log = logging.getLogger("orchestrator.workflow")

_PR_OPEN = "open"


def subject_verdict(
    gh: GitHubClient, subject: _records.ReportSubject,
) -> _evidence_models.ReportEvidence:
    """Prove the pull request a record bound to `subject` may be published onto, or refuse.

    One reading, under one boundary, proves any record bound to a report
    subject against its pull request, and the proved pull request travels on
    the verdict.

    A read that fails HOLDS, whichever of this reading's it is.
    """
    try:
        return _read_verdict(gh, subject)
    except Exception:
        log.exception(
            "the pull request a record is bound to (#%d) could not be read; "
            "holding the tick", subject.pr_number,
        )
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.HOLD,
            "the recorded pull request could not be read",
        )


def _read_verdict(
    gh: GitHubClient, subject: _records.ReportSubject,
) -> _evidence_models.ReportEvidence:
    """Take the whole pull-request reading, raising where one read fails.

    Spelled apart from the verdict above so that every read it makes is under
    one boundary: a verdict assembled from parts that each fell back to one of
    their own would be a publication proved against a world nobody saw whole.
    """
    if not gh.is_own_repository(subject.repo_slug):
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the transaction was recorded against another repository",
        )
    return _identified_verdict(gh, gh.get_pr(subject.pr_number), subject)


def receipt_verdict(
    state: PinnedState, pending: _records.PendingReport,
) -> _evidence_models.ReportEvidence | None:
    """Refuse until the code-publication receipt vouches for this commit and pull request.

    Asked beside the head because carrying the commit says the work is THERE
    and nothing about how it got there, and a report is a claim about work this
    orchestrator published. A damaged group HOLDS. A receipt naming another
    commit or pull request, or none at all, DEFERS, because what WRITES that
    receipt is the publication gate the stage behind this evidence reaches.
    """
    subject = pending.subject
    damaged = _late_receipt_damage._damaged_receipt(state)
    if damaged:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.HOLD,
            f"the code-publication receipt cannot be read ({damaged})",
        )
    if _late_publication_state._published_commit(state) != subject.source_sha:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "no code-publication receipt names the commit the report is about",
        )
    if _late_publication_state._published_pull_request(state) != subject.pr_number:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the code-publication receipt names another pull request",
        )
    return None


def _identified_verdict(
    gh: GitHubClient, pull_request: Any, subject: _records.ReportSubject,
) -> _evidence_models.ReportEvidence:
    """Prove the recorded pull request is one this report may be published onto.

    ENDED is asked first, whatever its head or its branch now says. The branch, the head
    repository, and the head commit then each DEFER where they disagree, and
    the head has to BE the recorded commit rather than carry it.
    """
    if _pr_reads.pr_state(pull_request) != _PR_OPEN:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.ENDED,
            "the recorded pull request is no longer open",
        )
    head = getattr(pull_request, "head", None)
    if getattr(head, "ref", None) != subject.branch:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the recorded pull request is not on the recorded branch",
        )
    if not gh.is_own_repository(getattr(getattr(head, "repo", None), "full_name", None)):
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the recorded pull request is built from another repository",
        )
    if getattr(head, "sha", None) != subject.source_sha:
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.DEFER,
            "the pull request has moved off the recorded commit",
        )
    return _evidence_models.ReportEvidence(
        _evidence_models.ReportEvidenceVerdict.PROVED,
        pull_request=pull_request,
    )
