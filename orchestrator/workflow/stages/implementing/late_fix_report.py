# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer report a fixing commit needs before it can be pushed."""
from __future__ import annotations

from orchestrator.git.verification import probes
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    completion_state,
    report_commits,
    report_delivery,
    report_delivery_state,
    report_record_state,
)
from orchestrator.workflow.stages.implementing import late_approval_reading
from orchestrator.workflow.stages.implementing.late_gate_models import _Gate


class FixPublicationChanged(Exception):
    """The candidate or the report read before the push no longer stands."""


class MissingFixReport(FixPublicationChanged):
    """The current pin holds no usable developer report for the candidate."""


def needs_report(state: PinnedState) -> bool:
    """Whether the fix is held for a report, even if an older report is still pinned."""
    if state.get(report_delivery.UNREPORTED_WORK):
        return True
    return late_approval_reading.report_required(state) and not source_commit(state)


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


def still_current(gate: _Gate) -> bool:
    """Check the synced pin before publishing a fix or acting on a report hold.

    The issue's writer claim excludes other pollers. An operator can still edit
    the pinned comment while the transport prepares the push. A changed or
    unreadable pin withholds this tick's state from subsequent writes.
    """
    return not report_commits.ReportCommit(gate.gh, gate.issue, gate.state).withholds()


def require_current(gate: _Gate, branch: str, candidate: str) -> None:
    """Reread the pinned report and verify that it describes the outgoing commit."""
    if not still_current(gate):
        raise FixPublicationChanged
    if not late_approval_reading.report_required(gate.state):
        return
    if not candidate or probes._head_sha(gate.worktree) != candidate:
        raise FixPublicationChanged
    if not describes_candidate(gate.state, gate.spec.slug, branch, candidate):
        raise MissingFixReport


def describes_candidate(state: PinnedState, repo_slug: str, branch: str, candidate: str) -> bool:
    """Whether the pinned report can be bound to this fix or already belongs to it."""
    if not candidate or state.get(report_delivery.UNREPORTED_WORK) or source_commit(state) != candidate:
        return False
    report = report_delivery_state.read_delivered_report(state)
    if report is None:
        report = report_record_state.read_pending_report(state)
        if report is None:
            return False
        subject = report.subject
        publication = (repo_slug, state.get("pr_number"), branch)
        if (subject.repo_slug, subject.pr_number, subject.branch) != publication:
            return False
    if report.location is not None and report.location.pr_number != state.get("pr_number"):
        return False
    return completion_state.binding_hold(state, report.receipt, branch, candidate) is None
