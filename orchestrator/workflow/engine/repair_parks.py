# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Checkpoint an operator repair against the pinned state that required it."""
from __future__ import annotations

import json
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator import config
from orchestrator.github import comments as github_comments
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import comments, guards, park_watermarks, record_admission, report_delivery


@dataclass(frozen=True)
class FixReportRepair:
    """The operator message and the marker that identifies it across polls."""

    reason: str
    marker: str
    message: str

    @classmethod
    def for_fix_approval(cls, commit: str) -> FixReportRepair:
        """A missing report on an approved fix whose current stage cannot resume its developer."""
        marker = f"size approval for `{commit}` is waiting for its developer report."
        return cls(
            report_delivery.UNDELIVERABLE_REPORT, marker,
            f"{config.HITL_MENTIONS} {marker} Restore the report for that commit in the pinned state and clear "
            "`developer_report_unreported_work`, or return the issue to `workflow:fixing` and reply to have "
            "the developer supply the report.",
        )

    def park(self, gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
        """Recover or post the notice before checkpointing all staged changes over the original pin."""
        if not self._recover_notice(gh, issue, state):
            guards._park_awaiting_human(gh, issue, state, self.message, reason=self.reason, bounded=True)
        state.set(report_delivery.OWED_REPORT, True)
        state.set("awaiting_human", True)
        state.set("park_reason", self.reason)
        if state.synced != json.dumps(state.state_data, sort_keys=True):
            record_admission.strictly_written(gh, issue, state)

    def _recover_notice(self, gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
        thread = gh.comments_after(issue, None, state_comment_id=state.comment_id)
        for notice in thread:
            carries_marker = self.marker in (notice.body or "")
            if carries_marker and github_comments.authored_by_us(notice, bot_login=gh._bot_login):
                said_before = comments._orchestrator_ids(state)
                comments._track_orchestrator_comment(state, notice.id)
                park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
                return True
        return False
