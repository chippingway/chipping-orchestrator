# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A reviewer the cybersecurity filter stops again leaves the drift baseline where it stood.

A continue answering a cyber-policy park hands its reviewer the thread
through it, words beside the command included, and a round that runs settles
what its prompt carried. A reviewer the filter stopped again reviewed
nothing, so the park it takes keeps the baseline the developer report was
held to: settled, the words would have the reviewer the next continue buys
refused that report as written against requirements the issue moved past.

A reviewer the usage limit stops again parks on the baseline its round
settled, as it always did: an issue edit its prompt carried is requirements
the report never saw, and the next continue hands them to the developer.
"""
from __future__ import annotations

import unittest

from tests.workflow.stages.validating import (
    test_review_flagged_continues as _flagged_continues,
    test_review_provider_stops as _stops,
)

# The drift baseline a developer report is held to.
_BASELINE = "user_content_hash"

# What an issue edit made while a reviewer waited on its quota leaves the
# report the developer last settled: written against requirements the issue
# has since moved past.
_EDITED_BODY = "The operator added a requirement while the reviewer waited for quota."
_UNDELIVERABLE = "report_undeliverable"


class FlaggedBaselineTest(unittest.TestCase, _flagged_continues._FlaggedTicks):
    """A worded continue whose reviewer is flagged again, then a bare one."""

    def test_a_flagged_retry_keeps_the_baseline(self) -> None:
        github, issue = self._flagged(_stops.WORDED_CONTINUE)
        parked = self._pinned(github, _stops.PARK_REASON, _BASELINE)
        self._retries(github, issue).assert_called_once()
        self.assertEqual(self._pinned(github, _stops.PARK_REASON, _BASELINE), parked)
        # The next continue's reviewer is handed the report as settled, and is
        # flagged again in turn.
        self._continues(issue, _stops.LATER_CONTINUE_ID)
        self._retries(github, issue).assert_called_once()
        self.assertEqual(self._pinned(github, _stops.PARK_REASON, _BASELINE), parked)


class LimitedBaselineTest(unittest.TestCase, _flagged_continues._FlaggedTicks):
    """An issue edit under a usage-limit park, a continue whose reviewer hits the limit again, then another."""

    def test_a_limited_retry_settles_the_baseline(self) -> None:
        github, issue = self._seeded()
        self._assert_parked(github, issue, _stops.LIMIT_STOP)
        parked = self._pinned(github, _BASELINE)
        issue.body = _EDITED_BODY
        self._continues(issue, _stops.CONTINUE_ID)
        self._retries(github, issue, _stops.stopped_cli(_stops.LIMIT_STOP)).assert_called_once()
        self.assertEqual(self._pinned(github, _stops.PARK_REASON), (_stops.USAGE_LIMIT,))
        self.assertNotEqual(self._pinned(github, _BASELINE), parked)
        # The next continue spawns no reviewer over a report the edit outran.
        self._continues(issue, _stops.LATER_CONTINUE_ID)
        self._retries(github, issue, _stops.stopped_cli(_stops.LIMIT_STOP)).assert_not_called()
        self.assertEqual(self._pinned(github, _stops.PARK_REASON), (_UNDELIVERABLE,))


if __name__ == "__main__":
    unittest.main()
