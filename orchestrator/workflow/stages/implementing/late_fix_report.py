# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer report a fixing commit needs before it can be pushed."""
from __future__ import annotations

from orchestrator.git.verification import probes
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import completion_state, report_commits, report_delivery, report_locations
from orchestrator.workflow.stages.implementing import late_approval_reading, late_fix_report_records
from orchestrator.workflow.stages.implementing.late_gate_models import _Gate


class FixPublicationChanged(Exception):
    """The candidate or the report read before the push no longer stands."""


class MissingFixReport(FixPublicationChanged):
    """The current pin holds no usable developer report for the candidate."""


def needs_report(state: PinnedState) -> bool:
    """Whether the fix is held for a report, even if an older report is still pinned.

    A report already SETTLED on the commit the approval names, with nothing
    recorded since, is the report that approval was waiting for. A round can
    settle it before the approval is paid: its developer reported on a
    commit the pull request already carried, which a maintainer pushed after
    withdrawing the report the push was held for. The approval is then the
    recovery's to pay against that head, wherever the label is, and holding
    it for another report would send the issue between the two stages for
    good.
    """
    if state.get(report_delivery.UNREPORTED_WORK):
        return True
    if not late_approval_reading.report_required(state) or late_fix_report_records.source_commit(state):
        return False
    return late_fix_report_records.outstanding(state) or not late_fix_report_records.settled_on_approval(state)


def awaits_report(state: PinnedState) -> bool:
    """Whether a fixing round waits on its developer report: one owed its publication, or one its fix needs."""
    return report_delivery.owes_a_report(state) or needs_report(state)


def still_current(gate: _Gate) -> bool:
    """Check the synced pin before publishing a fix or acting on a report hold.

    The issue's writer claim excludes other pollers. An operator can still edit
    the pinned comment while the transport prepares the push. A changed or
    unreadable pin withholds this tick's state from subsequent writes.
    """
    return not report_commits.ReportCommit(gate.gh, gate.issue, gate.state).withholds()


def require_current(gate: _Gate, branch: str, candidate: str) -> None:
    """Reread the pinned report and verify that it describes the outgoing commit.

    A VERIFIED report is re-read where it was verified, and held to its digest
    and, on this pull request's description, to the rule its binding is held
    to (`late_fix_report_records.verified_report_stands`), here rather than
    after the push: pushed first, the fix would reach the reviewer with a
    report that can never settle, and the round would be spent on it. A
    re-read that did not return holds the push without asking anybody.
    """
    if not still_current(gate):
        raise FixPublicationChanged
    if not late_approval_reading.report_required(gate.state):
        return
    if not candidate or probes._head_sha(gate.worktree) != candidate:
        raise FixPublicationChanged
    stands = describes_candidate(gate.state, gate.spec.slug, branch, candidate) and (
        late_fix_report_records.verified_report_stands(gate)
    )
    if not stands:
        raise FixPublicationChanged if stands is None else MissingFixReport


def describes_candidate(state: PinnedState, repo_slug: str, branch: str, candidate: str) -> bool:
    """Whether the pinned report can be bound to this fix or already belongs to it.

    With no report outstanding, the one already settled on this pull request
    about this very commit is the one that belongs to it
    (`report_locations.settled_publication`).
    """
    if not candidate or state.get(report_delivery.UNREPORTED_WORK):
        return False
    number = state.get("pr_number")
    if not late_fix_report_records.outstanding(state):
        return report_locations.settled_publication(state, repo_slug, number, branch, candidate) is not None
    report = late_fix_report_records.report_on(state, repo_slug, branch)
    if report is None or late_fix_report_records.source_commit(state) != candidate:
        return False
    if report.location is not None and report.location.pr_number != number:
        return False
    return completion_state.binding_hold(state, report.receipt, branch, candidate) is None
