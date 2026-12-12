# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A worded continue withdrawn before the reviewer it bought starts buys nothing.

The batch that answered a cyber-policy park carried the continue, and the
reviewer's own read of the thread, taken once it was deleted, does not. The
words beside the command are requirements that read is held to, so the
thread moved past what the round was due to hand its reviewer, and the round
is held. Like every hold of a round a continue bought, that hold puts the park
back as it stood, floor included, so no later poll spawns a reviewer over the
flagged subject without a continue.

A withdrawal takes effect only where it holds the round, or where a later
tick reads the thread after a hold. A bare continue is no requirement:
deleted after the batch read it, it leaves the reviewer's read as it was, and
the reviewer it bought starts.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.workflow.engine import prompt_context as _prompt_context
from tests.workflow.stages.validating import (
    test_review_flagged_continues as _flagged_continues,
    test_review_provider_stops as _stops,
)

# What the hold has to leave as the park stood: its reason, its floor, and the
# runs spent.
_PARK = (_stops.PARK_REASON, _stops.PARKED_ON, _stops.AGENT_RUNS_USED)


class _WithdrawnBeforeLaunch:
    """The reviewer's own read of the thread, taken once `reply` was deleted."""

    def __init__(self, issue, reply) -> None:
        self._issue = issue
        self._reply = reply
        self._read = _prompt_context._delivered_thread

    def __call__(self, *args, **kwargs):
        self._issue.comments.remove(self._reply)
        return self._read(*args, **kwargs)


class FlaggedWithdrawalTest(unittest.TestCase, _flagged_continues._FlaggedTicks):
    """A worded continue deleted between the batch that read it and the reviewer's own read."""

    def test_a_withdrawn_continue_buys_nothing(self) -> None:
        github, issue = self._flagged(_stops.WORDED_CONTINUE)
        parked = self._pinned(github, *_PARK)
        withdrawn = _WithdrawnBeforeLaunch(issue, issue.comments[-1])
        with patch.object(_prompt_context, "_delivered_thread", side_effect=withdrawn):
            self._retries(github, issue).assert_not_called()
        self.assertEqual(self._pinned(github, *_PARK), parked)
        # The quiet tick after it spawns, posts, and writes nothing.
        self._assert_held(github, issue)


if __name__ == "__main__":
    unittest.main()
