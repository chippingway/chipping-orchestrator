# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records the developer report of a held fix is read from.

`late_fix_report` decides whether a fix may be pushed; these are the readings
it decides on. The report is outstanding while a delivery or a pending
transaction stands on the pinned comment, and its source commit is proved by
that record. Once settled, the handoff names the commit and pull request it
was settled on, which is what an approval paid after the settlement reads.
A report verified on a pull request's DESCRIPTION is the one reading that is
not on the comment: the binding refuses one whose body does not close the
issue and name the session (`report_locations.costs_the_description`), so the
same body is read before the push rather than after it.
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    completion_state,
    report_delivery_state,
    report_locations,
    report_record_state,
    report_settlement_state,
)
from orchestrator.workflow.stages.implementing import dev_pr, late_approval_reading, late_overflow
from orchestrator.workflow.stages.implementing.late_gate_models import _Gate

_PR_NUMBER = "pr_number"


def outstanding(state: PinnedState) -> bool:
    """Whether a report is recorded and not yet settled, readable or not."""
    return report_delivery_state.carries_delivered_report(state) or report_record_state.carries_pending_report(state)


def source_commit(state: PinnedState) -> str:
    """The source of the outstanding report, proved by its delivery, matching capture, or bound transaction."""
    if report_delivery_state.carries_delivered_report(state):
        report = report_delivery_state.read_delivered_report(state)
        if report is None:
            return ""
        if report.source_sha:
            return report.source_sha
        capture = completion_state.read(state)
        handoff = capture.standing_handoff if capture else None
        return handoff.source_sha if handoff and handoff.receipt == report.receipt else ""
    pending = report_record_state.read_pending_report(state)
    return pending.subject.source_sha if pending else ""


def settled_on_approval(state: PinnedState) -> bool:
    """Whether the last settled report is about the commit the approval names, on this pull request."""
    handoff = report_settlement_state.read_handoff(state)
    approved = (late_approval_reading._approved_commit(state), state.get(_PR_NUMBER))
    return handoff is not None and (handoff.source_sha, handoff.pr_number) == approved


def report_on(state: PinnedState, repo_slug: str, branch: str) -> Any:
    """The outstanding report recorded for this publication, or None.

    A delivery is not yet bound to a publication, so it is taken as recorded.
    A pending transaction already names one, and it has to be this repository,
    pull request and branch.
    """
    delivered = report_delivery_state.read_delivered_report(state)
    if delivered is not None:
        return delivered
    pending = report_record_state.read_pending_report(state)
    if pending is None:
        return None
    subject = pending.subject
    publication = (repo_slug, state.get(_PR_NUMBER), branch)
    return pending if (subject.repo_slug, subject.pr_number, subject.branch) == publication else None


def fits_the_description(gate: _Gate) -> bool:
    """Whether the description a verified report names still closes the issue and names the session.

    Asked first as if the body said nothing, which is true exactly where the
    report IS this pull request's description; only that report reads the
    pull request. A reading that did not return says too little, as an
    unnamed body does.
    """
    state = gate.state
    report = report_delivery_state.read_delivered_report(state) or report_record_state.read_pending_report(state)
    number = state.get(_PR_NUMBER)
    if not report_locations.costs_the_description(report, number, describes_the_issue=False):
        return True
    reading = late_overflow._PublicationReading._of(gate.gh, number)
    return reading is not None and report_locations.describes_the_issue(
        reading.pull_request, gate.issue.number, dev_pr._dev_pr_attribution(state), gate.gh.repo_slug,
    )
