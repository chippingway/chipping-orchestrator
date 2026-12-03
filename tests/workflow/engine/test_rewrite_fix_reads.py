# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A fixing replay whose report describes it, past the readings the recovery takes itself.

The retry's transport reads HEAD once more just before the push, and every
publication re-reads a report VERIFIED on PR #42 before the size gate
measures. Neither reading failing is evidence about the replay: the attempt,
the report and the checkout are kept, nothing is reset or announced, the
reply that released the retry stays pending, and the next poll publishes the
replay.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator import config
from orchestrator.git import push_questions
from orchestrator.github.pull_request_reports import ReportLookup, ReportPresence
from tests.git.base_sync import refresh_test_support as base
from tests.workflow import interleaving
from tests.workflow.engine import (
    held_fix_replay_support as held,
    rewrite_gate_holds_support as replies,
    rewrite_publication_test_support as world,
    rewrite_retry_test_support as retry,
)

# A re-read of the verified report that did not return.
UNREAD_REPORT = ReportLookup(ReportPresence.UNCONFIRMED)


class HeldFixReadsTest(retry.RetryCase):
    """A fixing replay its report describes, held where a reading past the recovery's own did not return."""

    def test_an_unread_head_keeps_the_replay(self) -> None:
        # HEAD stops reading as the transport reads the checkout again for the
        # push. Answered as a failed push, the recovery would reset the checkout
        # onto the anchor and park; nothing was sent, so the attempt is kept
        # and nothing is reset or announced. The next poll publishes the
        # replay, paying the debt the gate recorded ahead of the push, as it
        # would after a crash there.
        held.fix_report_on(self, retry.REPLAY)
        attempt = retry.attempt(self.gh)
        with world.races_the_reread(self, _unreads_head):
            self._ticks()
        self.assertFalse(self.git.ran(retry.RESET_ONTO_THE_ANCHOR))
        self.assertEqual(retry.attempt(self.gh), attempt)
        self.assertEqual((self.world.pushes, self.gh.posted_comments), ([], []))
        self.world.head = retry.REPLAY
        self._publishes_next()

    def test_an_unread_report_keeps_the_reply(self) -> None:
        # A reply releases the parked retry, and the re-read of the report
        # VERIFIED on PR #42 does not return. That hold decided nothing, so it
        # writes nothing: the reply stays pending, and the next poll, reading
        # the report again, publishes the replay on it.
        held.fix_report_on(self, retry.REPLAY)
        held.verified_on_the_pr(self, park_reason=retry.PARK_PUSH_FAILED)
        reply = replies.replies(self, "please retry")
        with patch.object(config, "ALLOWED_ISSUE_AUTHORS", (base.HUMAN_LOGIN,)):
            with patch.object(self.gh, "reread_report_location", return_value=UNREAD_REPORT) as reads:
                self._ticks()
                self.assertEqual(reads.call_count, 1)
            self.assertGreater(reply, retry.watermark(self.gh) or 0)
            self._publishes_next()

    def _publishes_next(self) -> None:
        """The next poll, reading everything, publishes the replay under the anchor's lease."""
        checked = interleaving._RacesTheStep(self.world.push, push_questions._asks)
        with patch.object(self.world, "push", checked):
            self._ticks()
        self.assertEqual(self.world.pushes, [retry.RETRIED])
        self.assertEqual(retry.head(self.gh), retry.REPLAY)


def _unreads_head(current) -> None:
    """HEAD stops reading as the git owner reads the candidate again for its push."""
    current.world.head = ""


if __name__ == "__main__":
    unittest.main()
