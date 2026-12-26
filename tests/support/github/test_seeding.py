# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one seeded issue starts as, and which share of its client each query reads back."""
from __future__ import annotations

import unittest

from orchestrator.github.pinned_state import SCHEMA_VERSION_KEY, SUPPORTED_SCHEMA_VERSION
from orchestrator.workflow.state import WorkflowLabel
from tests.support.fakes import FakeComment, FakeGitHubClient, IssueWorld, seeded

_ISSUE = 704
_NEIGHBOUR = 705
_REPLY_ID = 5000
_ROUND = "review_round"
_PARKED = "park_awaiting_human"
_NOTICE = "a notice"
_VALIDATING = WorkflowLabel.VALIDATING
_IN_REVIEW = WorkflowLabel.IN_REVIEW


def _says(world: IssueWorld) -> None:
    world.github.comment(world.issue, _NOTICE)


def _relabels(world: IssueWorld) -> None:
    world.github.set_workflow_label(world.issue, _IN_REVIEW, guarded=False)


def _writes(world: IssueWorld) -> None:
    state = world.state()
    state.set(_ROUND, 2)
    world.github.write_pinned_state(world.issue, state)


def _told(world: IssueWorld) -> tuple:
    """What the issue was said, what it was relabeled to, and how often it was reported parked."""
    return world.said(), world.relabels(), len(world.events(_PARKED))


def _touches(world: IssueWorld) -> None:
    """A notice, a relabel, and a park reported, all on `world`'s issue."""
    _says(world)
    _relabels(world)
    world.github.emit_event(_PARKED, issue_number=world.issue.number)


class SeededIssueTest(unittest.TestCase):
    """The four seeding calls in one, and the queries reading one issue's share back."""

    def test_seeds_one_issue_without_a_comment(self) -> None:
        reply = FakeComment(id=_REPLY_ID, body="a human reply")

        world = seeded(_ISSUE, label=_VALIDATING, comments=[reply], **{_ROUND: 1})

        github, issue = world
        self.assertIs(github.get_issue(_ISSUE), issue)
        with self.assertRaises(AttributeError):
            world.issue = issue
        self.assertEqual(github.workflow_label(issue), _VALIDATING)
        self.assertEqual(world.pinned(), {_ROUND: 1, SCHEMA_VERSION_KEY: SUPPORTED_SCHEMA_VERSION})
        self.assertEqual(world.state().get(_ROUND), 1)
        # Numbered above the reply it was seeded beside, and posted nowhere.
        self.assertEqual(world.state().comment_id, _REPLY_ID + 1)
        self.assertEqual(issue.comments, [reply])
        self.assertEqual(_told(world), ([], [], 0))
        world.assert_untouched(0)

    def test_each_world_reads_its_own_issue(self) -> None:
        github = FakeGitHubClient(stale_label_cache=True)
        neighbour = seeded(_NEIGHBOUR, label=_VALIDATING, github=github)
        world = seeded(_ISSUE, label=_VALIDATING, github=github)

        _touches(world)

        self.assertIs(neighbour.github, github)
        self.assertIs(github.get_issue(_NEIGHBOUR), neighbour.issue)
        self.assertEqual(_told(world), ([_NOTICE], [_IN_REVIEW], 1))
        # The stale label cache the client was built with: the relabel is
        # recorded and the issue as held still wears what it was seeded with.
        self.assertEqual(github.workflow_label(world.issue), _VALIDATING)
        self.assertEqual(_told(neighbour), ([], [], 0))
        # The one query that reads the whole client sees what was done to the other issue.
        with self.assertRaises(AssertionError):
            neighbour.assert_untouched(0)

    def test_untouched_fails_on_each_touch(self) -> None:
        for touch in (_says, _relabels, _writes):
            with self.subTest(touch=touch.__name__):
                world = seeded(_ISSUE, label=_VALIDATING, **{_ROUND: 1})
                touch(world)

                with self.assertRaises(AssertionError):
                    world.assert_untouched(0)

        # A write before the mark is no touch.
        world = seeded(_ISSUE, label=_VALIDATING, **{_ROUND: 1})
        _writes(world)
        world.assert_untouched(world.github.write_state_calls)


if __name__ == "__main__":
    unittest.main()
