# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records the developer report of a held fix is read from.

`late_fix_report` decides whether a fix may be pushed; these are the readings
it decides on. The report is outstanding while a delivery or a pending
transaction stands on the pinned comment, and its source commit is proved by
that record. Once settled, the handoff names the commit and pull request it
was settled on, which is what an approval paid after the settlement reads.
A VERIFIED report is the one reading that is not on the comment: the
settlement re-reads its location against the digest verified and holds its
author to the trust rule, and the binding refuses a description whose body
does not close the issue and name the session
(`report_locations.costs_the_description`), so each is read before the push
rather than after it -- on every route, and by the settlement's own reading.
"""
from __future__ import annotations

from typing import Any

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    completion_state,
    report_delivery_state,
    report_locations,
    report_publishing,
    report_record_state,
    report_settlement_state,
)
from orchestrator.workflow.stages.implementing import dev_pr, late_approval_reading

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


def verified_report_stands(gh: GitHubClient, issue: Issue, state: PinnedState) -> bool | None:
    """Whether a verified report on this pull request still reads as verified, or None where a reading did not return.

    Asked of the outstanding report, delivered or pending, whatever the
    label, since it is the report the publication's settlement will verify.
    Its location is re-read against the digest verified, and its author held
    to the trust rule, by the reading the settlement takes itself
    (`report_publishing.reads_the_verification`): a report removed, edited
    since, or written by an author this deployment refuses is not one that
    can settle, and pushed first the work would reach the reviewer with a
    report that never will. A report that IS this pull request's description
    must also still close the issue and name the session. A published report
    names no location yet, and one on another pull request is not this
    publication's, so neither is re-read here.
    """
    report = report_delivery_state.read_delivered_report(state) or report_record_state.read_pending_report(state)
    location = getattr(report, "location", None)
    if location is None or location.pr_number != state.get(_PR_NUMBER):
        return True
    lookup, trusted = report_publishing.reads_the_verification(gh, location, report.content_revision)
    standing = _standing(lookup.presence, trusted)
    if not (standing and report_locations.costs_the_description(report, location.pr_number, describes_the_issue=False)):
        return standing
    return report_locations.describes_the_issue(
        lookup.found, issue.number, dev_pr._dev_pr_attribution(state), gh.repo_slug,
    )


def _standing(presence: ReportPresence, trusted: bool | None) -> bool | None:
    """One verification reading as an answer: None where a request did not return, else whether it holds."""
    if presence is ReportPresence.UNCONFIRMED or (presence is ReportPresence.PRESENT and trusted is None):
        return None
    return presence is ReportPresence.PRESENT and bool(trusted)
