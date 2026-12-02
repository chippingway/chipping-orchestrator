# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records the developer report of a held fix is read from.

`late_fix_report` decides whether a fix may be pushed; these are the readings
it decides on. The report is outstanding while a delivery or a pending
transaction stands on the pinned comment, and its source commit is proved by
that record. Once settled, the handoff names the commit and pull request it
was settled on, which is what an approval paid after the settlement reads.
A VERIFIED report is the one reading that is not on the comment: the
settlement re-reads its location against the digest verified, and the binding
refuses a description whose body does not close the issue and name the
session (`report_locations.costs_the_description`), so both are read before
the push rather than after it.
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    completion_state,
    report_delivery_state,
    report_locations,
    report_record_state,
    report_settlement_state,
)
from orchestrator.workflow.stages.implementing import dev_pr, late_approval_reading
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


def verified_report_stands(gate: _Gate) -> bool | None:
    """Whether a verified report still reads as verified, or None where the reading did not return.

    Its location is re-read against the digest verified, as the settlement
    re-reads it (`report_publishing.verifies_the_report`): a report removed or
    edited since is not the report anybody verified, and pushed first the fix
    would reach the reviewer with a report that can never settle. A report
    that IS this pull request's description must also still close the issue
    and name the session. A published report names no location yet, so there
    is nothing to re-read.
    """
    state = gate.state
    report = report_delivery_state.read_delivered_report(state) or report_record_state.read_pending_report(state)
    location = getattr(report, "location", None)
    if location is None:
        return True
    lookup = gate.gh.reread_report_location(location, content_sha256=report.content_revision)
    if lookup.presence is not ReportPresence.PRESENT:
        return None if lookup.presence is ReportPresence.UNCONFIRMED else False
    if not report_locations.costs_the_description(report, state.get(_PR_NUMBER), describes_the_issue=False):
        return True
    return report_locations.describes_the_issue(
        lookup.found, gate.issue.number, dev_pr._dev_pr_attribution(state), gate.gh.repo_slug,
    )
