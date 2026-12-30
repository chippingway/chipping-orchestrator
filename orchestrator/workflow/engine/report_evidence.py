# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Everything a report transaction has to prove before it may complete.

Nothing here is inferred from an absence. "Nobody could say" and "it is so" are
different answers, and only one of them may be acted on -- which is why the
readings that failed come back as their own verdict rather than folded into the
refusals beside them, a request that raised included.

The publication is proved first, and by the caller
(`report_publication_evidence.subject_verdict`): `evidence_for` composes the
rest over the verdict it is handed. What a completion needs proved, and why the
pull request goes ahead of the rest, is in
`docs/state-machine.md#pinned-state` ("The developer-report transaction").

The rest follow, the checkout first, so a refusal there spares the requests
behind it: the checkout costs none at all, the remote reading costs one fetch, and
the requirements hash, asked last, costs a walk of the issue's comments.
"""
from __future__ import annotations

import logging
from typing import Any

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import comments as _trust, developer_reports as _reports
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    report_checkout_evidence as _checkout,
    report_evidence_models as _evidence_models,
    report_publication_evidence as _publication,
    report_records as _records,
    report_remote_evidence as _remote,
)

log = logging.getLogger("orchestrator.workflow")


def evidence_for(
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport,
    found: _evidence_models.ReportEvidence,
) -> _evidence_models.ReportEvidence:
    """Prove -- or refuse -- everything else one transaction needs to complete.

    `found` is the pull-request reading the caller already took. A refusal on it
    comes back as it is, with no local reading taken, and the proved pull
    request is what comes back on success, because a caller publishes against
    it rather than fetching one of its own.
    """
    if not found.proved:
        return found
    refused = _checkout.checkout_verdict(spec, issue, pending)
    if refused is not None:
        return refused
    adrift = _remote.remote_verdict(spec, issue, pending)
    if adrift is not None:
        return adrift
    receipted = _publication.receipt_verdict(state, pending)
    if receipted is not None:
        return receipted
    edited = _requirements_verdict(issue, state, pending)
    return found if edited is None else edited


def fresh_issue_reading(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport | _records.CurrentReport,
) -> tuple:
    """The issue read AGAIN, and what its requirements say about this report.

    Both halves of one fetch, because a settlement needs both -- it stamps its
    handoff with the label the issue is carrying -- and two fetches would be two
    answers. None for the issue is a fetch that did not happen, and the verdict
    beside it HOLDS. A settled report is asked over the subject it froze.
    """
    try:
        fresh = gh.get_issue(issue.number)
    except Exception:
        log.exception(
            "issue=#%d could not be re-read to say whether its requirements "
            "have moved since the run that wrote its developer report",
            issue.number,
        )
        return None, _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.HOLD,
            "the issue could not be re-read for its requirements",
        )
    return fresh, _requirements_verdict(fresh, state, pending)


def fresh_requirements_verdict(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport | _records.CurrentReport,
) -> _evidence_models.ReportEvidence | None:
    """Refuse a report the issue has moved under since the run, or None.

    The requirements half of `fresh_issue_reading`, HOLD for a failed re-read
    included.
    """
    return fresh_issue_reading(gh, issue, state, pending)[1]


def _requirements_verdict(
    issue: Issue,
    state: PinnedState,
    pending: _records.PendingReport | _records.CurrentReport,
) -> _evidence_models.ReportEvidence | None:
    """Refuse a report whose requirements have moved under it, or None.

    DEFER where they moved, rather than HOLD, because the route that ANSWERS an
    edit is the drift resume behind this owner. HOLD where the issue's comments,
    which the revision is computed over, would not read: an edit nobody could
    look for is not an issue whose requirements are unchanged.
    """
    try:
        current = _content_hash._compute_user_content_hash(
            issue, _comments._orchestrator_ids(state),
        )
    except Exception:
        log.exception(
            "issue=#%d could not be read to say whether its requirements have "
            "moved since the run that wrote its developer report; holding the "
            "tick", issue.number,
        )
        return _evidence_models.ReportEvidence(
            _evidence_models.ReportEvidenceVerdict.HOLD,
            "the issue's own requirements could not be read",
        )
    if current == pending.subject.requirements_revision:
        return None
    return _evidence_models.ReportEvidence(
        _evidence_models.ReportEvidenceVerdict.DEFER,
        "the issue requirements moved since the run that wrote the report",
    )


def refuses_for_good(
    gh: GitHubClient, pending: _records.PendingReport, pull_request: Any,
) -> bool:
    """Whether an owed transaction can never settle as the thread stands.

    Our comment under a publication's receipt no longer rendering as the
    report, or a verified location gone, changed or untrusted: content a human
    owns, which no retry settles. A reading nobody could take is not one.
    """
    if pending.mode is _records.ReportMode.PUBLISH:
        return _published_reading(gh, pending, pull_request) is ReportPresence.CHANGED
    lookup = gh.reread_report_location(
        pending.location, content_sha256=pending.content_revision,
    )
    if lookup.presence is not ReportPresence.PRESENT:
        return lookup.presence in {ReportPresence.ABSENT, ReportPresence.CHANGED}
    try:
        return not _trust.is_trusted_author(getattr(lookup.found, "user", None))
    except Exception:
        log.exception("the author of a verified developer report would not read")
        return False


def _published_reading(
    gh: GitHubClient, pending: _records.PendingReport, pull_request: Any,
) -> ReportPresence:
    """What the thread holds under a publication's receipt, posting nothing."""
    try:
        report = _reports.DeveloperReport(
            pr_number=pending.subject.pr_number,
            source_sha=pending.subject.source_sha,
            requirements_revision=pending.subject.requirements_revision,
            report_revision=pending.report_revision,
            receipt=pending.receipt,
            text=pending.report,
        )
    except _reports.ReportRefusedError:
        return ReportPresence.UNCONFIRMED
    return gh.find_developer_report(pull_request, report).presence
