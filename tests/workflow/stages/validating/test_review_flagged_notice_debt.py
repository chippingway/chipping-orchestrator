# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A cyber-policy park's owed notice is read back only from after its floor.

A notice an earlier park posted carries the same words when the provider
said the same thing, and once later posts age it out of the bounded comment
ledger, neither its author nor the ledger tells it from the notice a later
park still owes. Every earlier park's notice is at or below the floor that
later park was taken over -- the continue that bought its reviewer -- so the
tick that owes the notice says it again rather than settling the debt with
the older one.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.workflow.engine import comments as _comments
from tests.workflow.stages.validating import (
    test_review_flagged_continues as _flagged_continues,
    test_review_provider_stops as _stops,
)

# What a notice recorded leaves on the pinned comment: the floor it is, and no
# notice owed.
_RECORDED = (_stops.PARKED_ON, _flagged_continues._NOTICE_OWED)


class OlderNoticeTest(unittest.TestCase, _flagged_continues._FlaggedTicks):
    """A second flagged park whose notice GitHub rejected, over a first park's notice the ledger no longer holds."""

    def test_an_older_notice_settles_no_debt(self) -> None:
        github, issue = self._seeded()
        self._assert_parked(github, issue, _stops.FLAG_STOP)
        earlier = issue.comments[-1]
        self._ages_out(github, issue, earlier)
        self._continues(issue, github.next_reply_id(issue))
        with patch.object(github, "comment", side_effect=RuntimeError("rejected")), self.assertRaises(RuntimeError):
            self._retries(github, issue)
        self.assertIn(self._pinned(github, _flagged_continues._NOTICE_OWED)[0], earlier.body)
        # The quiet tick after it says the notice this park owes.
        self._retries(github, issue).assert_not_called()
        self.assertEqual(len(github.posted_comments), 2)
        said = issue.comments[-1]
        self.assertGreater(said.id, earlier.id)
        self.assertEqual(self._pinned(github, *_RECORDED), (said.id, None))

    def _ages_out(self, github, issue, notice) -> None:
        """Post to the pull request until `notice` is out of the bounded comment ledger."""
        state = github.read_pinned_state(issue)
        for _ in range(_comments._ORCH_COMMENT_ID_CAP):
            _comments._post_pr_comment(github, _stops.PR, state, "Routine status update.")
        github.write_pinned_state(issue, state)
        self.assertNotIn(notice.id, _comments._orchestrator_ids(state))


if __name__ == "__main__":
    unittest.main()
