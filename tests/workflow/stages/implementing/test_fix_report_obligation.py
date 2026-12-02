# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which pinned records hold a reviewer-requested fix for its developer report.

The obligation a size measurement freezes for a fixing candidate
(`late_fix_report_required`) and the one an approval carries past it
(`late_approved_fix_report`) are read beside the report records themselves, so
each is seeded here exactly as the pinned comment would carry it.
"""
from __future__ import annotations

import unittest
from types import MappingProxyType

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import report_delivery, report_records, report_settlement_state
from orchestrator.workflow.stages.implementing import late_fix_report
from orchestrator.workflow.state import WorkflowLabel
from tests.support.fakes import make_issue
from tests.workflow.fixtures import SHA_LENGTH
from tests.workflow.report_values import _recovered_report

ISSUE = 2_546
PR = 2_545
APPROVED = "a" * SHA_LENGTH

# An approval paid for the fix, carrying its report obligation.
_APPROVAL = MappingProxyType({"pr_number": PR, "late_approved_sha": APPROVED, "late_approved_fix_report": True})

# A delivered fix report that names the commit it describes.
_SOURCED = _recovered_report(make_issue(ISSUE), route=WorkflowLabel.FIXING, source_sha=APPROVED)


def _settled_on(pr_number: int) -> dict:
    """The handoff a report settled on the approved commit at `pr_number` leaves on the comment."""
    state = PinnedState(state_data={})
    report_settlement_state.record_handoff(state, report_records.ReportHandoff(
        receipt=f"issue-{ISSUE}-report-1", pr_number=pr_number, report_revision=1,
        source_sha=APPROVED, settled_under=WorkflowLabel.FIXING,
    ))
    return state.state_data


class FixReportObligationTest(unittest.TestCase):
    """The size-gate obligations hold a fix exactly where no report answers them."""

    def test_each_obligation_against_its_records(self) -> None:
        for case, recorded, held in (
            ("no obligation at all", {}, False),
            ("a measurement that froze the obligation", {"late_fix_report_required": True}, True),
            ("a measurement flag outside the stored boolean", {"late_fix_report_required": "true"}, False),
            ("an approval no report settled", dict(_APPROVAL), True),
            ("an approval its report settled on", {**_APPROVAL, **_settled_on(PR)}, False),
            ("a settlement on another pull request", {**_APPROVAL, **_settled_on(PR + 1)}, True),
            ("a delivered report naming its commit", {**_APPROVAL, **_SOURCED}, False),
            ("work the report does not describe", {
                **_APPROVAL, **_SOURCED, report_delivery.UNREPORTED_WORK: True,
            }, True),
        ):
            with self.subTest(case=case):
                state = PinnedState(state_data=dict(recorded))
                self.assertEqual(late_fix_report.needs_report(state), held)


if __name__ == "__main__":
    unittest.main()
