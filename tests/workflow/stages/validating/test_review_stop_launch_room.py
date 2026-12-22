# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The room a reviewer's launch leaves for the park its provider's stop takes.

A reviewer spec configured after the developer report settled is no part of
the room that settlement reserved, so the launch is measured again as it goes
out: beside the charge behind it and the park a reviewer returning no verdict
takes, each at its widest (`review_records.beside_a_park`). A launch with no
room for those spawns nothing, and one the cybersecurity filter then stops is
parked for a continue to answer. Either way the next poll spawns no reviewer.

The usage accounting the reviewer's own run adds lands ahead of its park and
is reserved by neither measurement -- here it is the first the issue records
-- so where it takes the last of the room no park is recorded. The next
launch is measured over it, and refused while the spec stays as long.

A Claude reviewer is stopped by no such filter, so its launch keeps the room
it always had: a crashed one is retried beside a spec that leaves no room for
a Codex reviewer's park.
"""
from __future__ import annotations

import unittest
from types import MappingProxyType
from unittest.mock import patch

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY, pinned_state_body
from orchestrator.workflow.stages.validating import review_records as _review_records
from tests.agents import codex_stream_cases as _streams
from tests.workflow.published_reports import publishes_the_report
from tests.workflow.stages.validating import validating_review_test_support as review_support

# How much of the room the settled report leaves is not the reviewer guidance
# configured into the spec: from none, so the spec alone overflows the
# comment, to room for the launch, its charge, and the park with the notice it
# owes, in steps narrower than the notice.
_WIDEST_SPARE = 2_560
_SPARE_STEP = 32
_SPARES = range(0, _WIDEST_SPARE, _SPARE_STEP)

# A reviewer run the cybersecurity filter stopped.
_FLAGGED = review_support._agent(last_message="", stdout=_streams.FLAGGED_STDOUT, exit_code=1)

# What a first poll leaves: the reviewers it spawned, the park recorded, and
# the notices posted.
_NOTHING = (0, None, 0)
_PARKED = (1, "reviewer_cyber_policy", 1)
_UNRECORDED = (1, None, 0)

# How a reviewer spec carrying the guidance is spelled, per backend.
_QUOTE = '"'
_CODEX_SPEC = f"codex -c 'developer_instructions={_QUOTE}{{}}{_QUOTE}'"
_CLAUDE_SPEC = "claude --append-system-prompt {}"

# A Claude reviewer that crashed, and the room its retry's spec leaves: less
# than a Codex reviewer's launch is held to.
_CRASHED = review_support._agent(last_message="", exit_code=1, stderr="claude crashed")
_CLAUDE = MappingProxyType({"REVIEW_AGENT": "claude", "REVIEW_AGENT_ARGS": (), "REVIEW_AGENT_SPEC": "claude"})
_CLAUDE_SPARE = 256
_FAILED = "reviewer_failed"

# What a returned reviewer, or the park it takes, may spell `null`: the notice
# the park owes, and the owed round and its requirements the return discharges.
_DROPPED = (
    "reviewer_cyber_policy_notice_owed",
    "validating_reviewer_owes_a_round",
    "validating_reviewer_round_requirements",
)


class StopLaunchRoomTest(unittest.TestCase, review_support.FreshReviewFixtureMixin):
    """A reviewer spec that fills the comment, its reviewer flagged, and the poll after."""

    def test_the_next_poll_spawns_no_reviewer(self) -> None:
        outcomes = set()
        for spare in _SPARES:
            with self.subTest(spare=spare), self.assertLogs("orchestrator.workflow", "WARNING"):
                first, spawned_again = self._polls(spare)
                self.assertIn(first, {_NOTHING, _PARKED, _UNRECORDED})
                self.assertEqual(spawned_again, 0)
                outcomes.add(first)
        # The spares reach a comment too full for the launch and one with
        # room for its park.
        self.assertLessEqual({_NOTHING, _PARKED}, outcomes)

    def _polls(self, spare: int) -> tuple:
        """What a first poll leaves under a spec leaving `spare` of the room, and how many reviewers the next spawns."""
        github, issue = self._seeded()
        publishes_the_report(github, issue)
        with patch.multiple(config, **_configured(github.pinned_data(issue.number), spare)):
            spawned = self._spawns(github, issue)
            pinned = github.pinned_data(issue.number)
            first = (spawned, pinned.get("park_reason"), len(github.posted_comments))
            return first, self._spawns(github, issue)

    def _spawns(self, github, issue) -> int:
        """How many reviewers one poll spawns, every one flagged."""
        return self._run_validating(github, issue, run_agent=_FLAGGED)[review_support.RUN_AGENT].call_count


class ClaudeLaunchRoomTest(unittest.TestCase, review_support.FreshReviewFixtureMixin):
    """A Claude reviewer that crashed, retried under a spec that fills the comment."""

    def test_a_crash_retry_launches_as_before(self) -> None:
        github, issue = self._seeded()
        publishes_the_report(github, issue)
        with patch.multiple(config, **_CLAUDE):
            self._run_validating(github, issue, run_agent=_CRASHED)
        self.assertEqual(github.pinned_data(issue.number)["park_reason"], _FAILED)
        filling = _configured(github.pinned_data(issue.number), _CLAUDE_SPARE, _CLAUDE_SPEC)
        with patch.multiple(config, **filling):
            self._run_validating(github, issue, run_agent=_CRASHED)
            retried = self._run_validating(github, issue, run_agent=_CRASHED)[review_support.RUN_AGENT]
        retried.assert_called_once()
        self.assertEqual(github.pinned_data(issue.number).get("park_reason"), _FAILED)
        self.assertEqual(len(github.posted_comments), 2)


class LaunchMeasurementTest(unittest.TestCase):
    """What a Codex reviewer's launch is measured beside."""

    def test_it_spells_what_the_return_drops(self) -> None:
        measured = _review_records.beside_a_park(PinnedState(state_data={})).state_data
        for dropped in _DROPPED:
            with self.subTest(field=dropped):
                self.assertIn(dropped, measured)
                self.assertIsNone(measured[dropped])


def _configured(pinned: dict, spare: int, spelled: str = _CODEX_SPEC) -> dict:
    """A reviewer configured with guidance taking all but `spare` of the room `pinned` leaves, Codex by default."""
    guidance = "r" * (MAX_PINNED_BODY - len(pinned_state_body(pinned)) - spare)
    spec = spelled.format(guidance)
    backend, arguments = config._parse_agent_spec("REVIEW_AGENT", spec)
    return {"REVIEW_AGENT": backend, "REVIEW_AGENT_ARGS": arguments, "REVIEW_AGENT_SPEC": spec}


if __name__ == "__main__":
    unittest.main()
