# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The repair notice a fix owing its report parks under beside an interrupted base rebase, and its reply.

The notice is adopted on a later poll only by the hidden receipt it carries,
never by its words, and the reply it asks for -- once the operator has
cleared the anchor's fields -- is the fixing stage's, which resumes the
developer on it. A retry whose verified report the fix decision refuses
parks for the same repair, with the reply that released it left unread.
"""
from __future__ import annotations

import unittest
from functools import partial
from types import MappingProxyType
from unittest.mock import patch

from orchestrator import config
from orchestrator.workflow.engine import issue_processing
from tests.git.base_sync import refresh_test_support as base
from tests.workflow import drift_reports
from tests.workflow.engine import (
    held_fix_replay_support as held,
    rewrite_gate_holds_support as replies,
    rewrite_retry_test_support as retry,
)
from tests.workflow.fixtures import LABEL_FIXING, _agent, _PatchedWorkflowMixin

# The park the notice is posted under, which a reply to it releases.
PARK_REPAIR = "auto_base_rebase_failed"

# The fix the notice parks, owing its report beside the anchor.
DEV_SESSION = "dev-session"
UNREPORTED_FIX = MappingProxyType({
    "label": LABEL_FIXING, "developer_report_unreported_work": True,
    "dev_agent": "claude", "dev_session_id": DEV_SESSION, "last_action_comment_id": 1,
})


class RepairNoticeTest(retry.RetryCase):
    """The notice a fix owing its report parks under beside an interrupted rebase, and the reply it asks for."""

    def test_a_quoted_notice_is_not_adopted(self) -> None:
        # A reply quoting the notice's words, under the orchestrator's own
        # account, carries no receipt: the notice is posted, once, and the
        # reply stays unread.
        self._fresh(**UNREPORTED_FIX)
        quote = self.gh.next_reply_id(self.gh.get_issue(retry.ISSUE))
        sentence = f"An interrupted base rebase also owns this checkout (anchor `{retry.ANCHOR}`)."
        self._add_comment(quote, f"> {sentence}\n\nPlease preserve my local fix.", self.gh._bot_login)
        self._ticks()
        self.assertEqual(len(self.gh.posted_comments), 1)
        self.assertGreater(quote, retry.watermark(self.gh) or 0)

    def test_a_refused_report_parks_for_repair(self) -> None:
        # A reply releases the parked retry, and the report VERIFIED on PR #42
        # was edited since. The decision refuses it ahead of the gate, so the
        # retry is no hold to land: it parks for the anchor's repair, the
        # attempt and the pull request kept, one notice over two polls, and
        # the reply left unread for the operator's answer.
        held.fix_report_on(self, retry.REPLAY)
        held.verified_on_the_pr(self, park_reason=retry.PARK_PUSH_FAILED)
        verified = self.gh.get_pr(base.PR_NUMBER).issue_comments[-1]
        verified.body = f"{verified.body}\n\nEdited after verification."
        attempt = retry.attempt(self.gh)
        reply = replies.replies(self, "please retry")
        with patch.object(config, "ALLOWED_ISSUE_AUTHORS", (base.HUMAN_LOGIN,)):
            self._ticks()
            self._ticks()
        self.assertEqual(retry.attempt(self.gh), attempt)
        self.assertEqual(retry.head(self.gh), retry.ANCHOR)
        self.assertEqual(retry.parked(self.gh), (True, PARK_REPAIR))
        self.assertEqual(len(self.gh.posted_comments), 1)
        self.assertGreater(reply, retry.watermark(self.gh) or 0)

    def test_a_cleared_anchor_hands_the_reply_on(self) -> None:
        # The operator clears the anchor's fields as the notice asks, and
        # replies. The refresh holds the branch for the report it still owes,
        # so the reply is the fixing stage's, and the developer resumes on it.
        self._fresh(**UNREPORTED_FIX)
        self._ticks()
        issue = self.gh.get_issue(retry.ISSUE)
        state = self.gh.read_pinned_state(issue)
        state.state_data.update(retry.RETIRED)
        self.gh.write_pinned_state(issue, state)
        replies.replies(self, "The anchor is reconciled. Please finish the developer report.")
        route = partial(issue_processing._route_issue_to_handler, self.gh, self.spec, issue, LABEL_FIXING)
        with patch.object(config, "ALLOWED_ISSUE_AUTHORS", (base.HUMAN_LOGIN,)):
            self._ticks()
            with patch(drift_reports._WORKTREE_PATH, return_value=drift_reports._EXISTING_WORKTREE):
                mocks = _PatchedWorkflowMixin()._run(
                    route, run_agent=_agent(session_id=DEV_SESSION),
                    head_shas=(retry.REPLAY,), fetched_branch_tip=retry.ANCHOR,
                )
        self.assertTrue(mocks["run_agent"].called)


if __name__ == "__main__":
    unittest.main()
