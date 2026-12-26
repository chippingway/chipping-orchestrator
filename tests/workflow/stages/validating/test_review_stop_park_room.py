# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The room a provider stop's park reserves for the notice it records.

A park only `/orchestrator continue` answers records the notice it was posted
as beside its flags, and that record is written only once the notice is
posted. So the park is prepared with it reserved at the widest a comment id is
recorded at, beside the notice the park owes until then, which it lands with
ahead of posting -- or without, where the comment has no room for that. A
comment with room for the park's flags and not for its record of the notice
takes no notice, rather than one the park's own write then has no room to
follow.
"""
from __future__ import annotations

import unittest

from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import review_subjects as _review_subjects
from orchestrator.workflow.stages.validating import models as _models, provider_stops as _provider_stops
from tests.agents import codex_stream_cases as _streams
from tests.support.fakes import FakeComment, FakeGitHubClient, FakeUser, make_issue
from tests.workflow.stages.validating import (
    review_park_test_support as _parked,
    validating_review_test_support as review_support,
)

ISSUE = 1_822

PR = 1_823

# An earlier notice of this orchestrator's, the thread read through it, its id
# as wide as one is recorded -- so the park's notice is numbered as wide, and
# the mark the park stamps through it is too.
_EARLIER_NOTICE = _pinned_values.MAX_RECORDED_NUMBER - 10

# How far short of its ceiling the comment is filled: from no room at all to
# room for the park, the notice it owes, and its record, in steps narrower
# than that record.
_WIDEST_SPARE = 1_280
_SPARE_STEP = 8
_SPARES = range(0, _WIDEST_SPARE, _SPARE_STEP)

# The notice already on the thread, posted as this orchestrator's own.
_EARLIER = FakeComment(id=_EARLIER_NOTICE, body="an earlier notice", user=FakeUser("orchestrator"))

# The subject the stopped reviewer was handed.
_SUBJECT = _review_subjects.ReviewSubject(pr_number=PR, commit="c0ffee", requirements_revision="baseline", report=None)

# What a tick leaves: whether a notice went out, the park recorded, and
# whether that park records the notice. Either nothing at all, or all three.
_NOTHING = (False, None, False)
_PARKED = (True, "reviewer_cyber_policy", True)

# A reviewer run its provider's cybersecurity filter stopped.
_FLAGGED = _models._ReviewerRun(
    wt=None,
    round_n=1,
    pr_number=PR,
    agent_result=review_support._agent(last_message="", stdout=_streams.FLAGGED_STDOUT, exit_code=1),
    delivery=None,
    subject=_SUBJECT,
    resolved_over={},
)


class StopParkRoomTest(unittest.TestCase):
    """A provider stop's notice goes out only where its park, and the notice it records, have room to follow."""

    def test_a_notice_goes_out_only_beside_its_park(self) -> None:
        outcomes = set()
        for spare in _SPARES:
            with self.subTest(spare=spare), self.assertLogs("orchestrator.workflow", "WARNING"):
                outcome = self._parks(spare)
                self.assertIn(outcome, {_NOTHING, _PARKED})
                outcomes.add(outcome)
        # The spares reach both: a comment too full for the park, and one
        # with room for it.
        self.assertEqual(outcomes, {_NOTHING, _PARKED})

    def _parks(self, spare: int) -> tuple:
        """What a flagged reviewer's park leaves over a comment `spare` short of its ceiling."""
        github = FakeGitHubClient()
        issue = make_issue(ISSUE)
        github.add_issue(issue)
        issue.comments.append(_EARLIER)
        github.seed_state(
            ISSUE, pr_number=PR, review_round=1,
            last_action_comment_id=_EARLIER_NOTICE, orchestrator_comment_ids=[_EARLIER_NOTICE],
        )
        _parked.fills_to(_World(github, issue), spare)
        state = github.read_pinned_state(issue=issue)
        self.assertTrue(_provider_stops.parks_a_provider_stop(github, issue, state, _FLAGGED))
        pinned = github.pinned_data(ISSUE)
        return (
            bool(github.posted_comments),
            pinned.get("park_reason"),
            pinned.get("reviewer_cyber_policy_floor_comment_id") == issue.comments[-1].id,
        )


class _World:
    """The issue `fills_to` fills the pinned comment of."""

    def __init__(self, github: FakeGitHubClient, issue) -> None:
        self.github = github
        self.issue = issue


if __name__ == "__main__":
    unittest.main()
