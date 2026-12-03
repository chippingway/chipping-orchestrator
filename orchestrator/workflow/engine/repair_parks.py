# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Checkpoint an operator repair against the pinned state that required it."""
from __future__ import annotations

import json
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github import comments as github_comments
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import comments, guards, park_watermarks, record_admission, report_delivery

# The hidden receipt a repair notice carries, naming the anchor it was posted
# for. Closed right after the anchor, so a notice for one anchor claims no
# comment about another; hidden, so a reply quoting the notice's words -- even
# one written under the orchestrator's own account -- carries no receipt.
_RECEIPT = "<!--orchestrator-fix-report-repair:anchor={anchor}-->"


@dataclass(frozen=True)
class FixReportRepair:
    """The operator message, and the anchor whose hidden receipt identifies it across polls."""

    reason: str
    anchor: str
    message: str

    @property
    def marker(self) -> str:
        """The receipt the posted notice carries, and the one a later poll adopts it by."""
        return _RECEIPT.format(anchor=self.anchor)

    def park(self, gh: GitHubClient, issue: Issue, state: PinnedState) -> None:
        """Recover or post the notice before checkpointing all staged changes over the original pin."""
        if not self._recover_notice(gh, issue, state):
            notice = f"{self.message}\n\n{self.marker}"
            guards._park_awaiting_human(gh, issue, state, notice, reason=self.reason, bounded=True)
        state.set(report_delivery.OWED_REPORT, True)
        state.set("awaiting_human", True)
        state.set("park_reason", self.reason)
        if state.synced != json.dumps(state.state_data, sort_keys=True):
            record_admission.strictly_written(gh, issue, state)

    def _recover_notice(self, gh: GitHubClient, issue: Issue, state: PinnedState) -> bool:
        """Adopt a notice an earlier park posted before its pin write was lost, rather than posting it twice."""
        thread = gh.comments_after(issue, None, state_comment_id=state.comment_id)
        for notice in thread:
            carries_marker = self.marker in (notice.body or "")
            if carries_marker and github_comments.authored_by_us(notice, bot_login=gh._bot_login):
                said_before = comments._orchestrator_ids(state)
                comments._track_orchestrator_comment(state, notice.id)
                park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
                return True
        return False
