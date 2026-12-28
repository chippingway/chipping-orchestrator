# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which reason a park leaves on the record, beside the one its event carries.

A park says what it is for on the event stream every time. The pinned record
keeps that reason only where the caller asks, so a park nobody has to tell
apart takes down whatever reason an earlier park left standing.
"""

from __future__ import annotations

import unittest

from orchestrator.workflow.engine import guards as _guards
from tests.support.fakes import IssueWorld, seeded
from tests.workflow.fixtures import LABEL_VALIDATING

_ISSUE_NUMBER = 2708
_NOTICE = "this issue is waiting on a human"
_REASON = "review_cap"
_EARLIER_REASON = "unmergeable"
_PARK_EVENT = "park_awaiting_human"
_TIMESTAMP = "ts"


class ParkReasonTest(unittest.TestCase):
    """The durable reason follows `keep_reason`; the event does not."""

    def test_only_a_kept_reason_reaches_the_record(self) -> None:
        # An earlier park's reason never survives either way, and the event is
        # the same record whichever the caller asked for: neither flag is part
        # of what the sinks are told.
        cases = (
            ("unasked", {}, None),
            ("declined", {"keep_reason": False}, None),
            ("kept", {"keep_reason": True}, _REASON),
            ("kept by a bounded park", {"keep_reason": True, "bounded": True}, _REASON),
        )
        for described, flags, recorded in cases:
            with self.subTest(reason=described):
                world = self._parked(**flags)

                self.assertIs(world.pinned().get("awaiting_human"), True)
                self.assertEqual(world.pinned().get("park_reason"), recorded)
                self.assertEqual(
                    [{**event, _TIMESTAMP: None} for event in world.events(_PARK_EVENT)],
                    [{
                        _TIMESTAMP: None,
                        "event": _PARK_EVENT,
                        "repo": world.github.repo_slug,
                        "issue": _ISSUE_NUMBER,
                        "stage": "validating",
                        "reason": _REASON,
                        "pr_number": _ISSUE_NUMBER,
                    }],
                )

    def _parked(self, **flags: bool) -> IssueWorld:
        """An issue parked over an earlier park's reason, its record written back."""
        world = seeded(_ISSUE_NUMBER, label=LABEL_VALIDATING, park_reason=_EARLIER_REASON)
        state = world.state()
        _guards._park_awaiting_human(
            world.github, world.issue, state, _NOTICE, reason=_REASON, pr_number=_ISSUE_NUMBER, **flags,
        )
        world.github.write_pinned_state(world.issue, state)
        return world
