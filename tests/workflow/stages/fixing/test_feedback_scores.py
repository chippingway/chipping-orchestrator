# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The fixing round a human's pull-request comment opens, which delivers no automated findings to score.

Its prompt asks for no score, and scores the developer gives anyway are
recorded as `unrequested`, none kept.
"""
from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from orchestrator.observability.analytics.observations import attachments
from tests.support import task_snapshots as _sinks
from tests.workflow import captured_fixes as _held, fix_reports as world
from tests.workflow.stages.fixing import captured_feedback_support as support

ISSUE = 2_436

PR = 24_360


class HumanFeedbackScoreTest(unittest.TestCase, support.FeedbackTicks):
    """A human's comment on an approved pull request, which the developer is handed alone."""

    def test_human_feedback_asks_for_no_score(self) -> None:
        sink = self.enterContext(_sinks.collection(True))
        self.opened(ISSUE, PR, committed=False)
        scored = MagicMock(
            side_effect=world._Runs(f"{_sinks.SCORES}\n{world.reported()}"),
        )
        ran = self.dispatched(scored, analytics_log_path=sink, **_held.UNMOVED)[_held.RUN_AGENT]
        self.assertNotIn(attachments.FINDING_ASSESSMENTS, ran.call_args.args[1])
        scores = [score for _, score in _sinks.scored(sink)]
        self.assertEqual(scores, ["unrequested"])


if __name__ == "__main__":
    unittest.main()
