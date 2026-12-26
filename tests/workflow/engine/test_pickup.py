# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Pickup behavior for unlabeled issues: legacy decompose-off shortcut to
implementing, the `ALLOWED_ISSUE_AUTHORS` allowlist (case-insensitive
match, empty-list disables filter), and the anchors the one start publishes for
either route before dispatching a stage in the same tick."""
from __future__ import annotations

import unittest
from dataclasses import dataclass
from types import ModuleType
from unittest.mock import patch

from orchestrator import config
from orchestrator.workflow.engine import pickup
from orchestrator.workflow.stages.decomposition import run as _decomposing
from orchestrator.workflow.stages.implementing import handler as _implementing
from tests.support.fakes import FakeGitHubClient, make_issue
from tests.workflow.fixtures import _TEST_SPEC, _agent, _PatchedWorkflowMixin

_DECOMPOSE_CONFIG = "DECOMPOSE"
_ALLOWLIST_CONFIG = "ALLOWED_ISSUE_AUTHORS"
_CLARIFICATION_MESSAGE = "need clarification"
_IMPLEMENTING_LABEL = "workflow:implementing"
_DECOMPOSING_LABEL = "workflow:decomposing"
_ISSUE_NUMBER = 1
_START = "_start"
_DECOMPOSING_GREETING = ":robot: orchestrator picking this up; decomposing."
_IMPLEMENTING_GREETING = (
    ":robot: orchestrator picking this up. Decomposition stage is "
    "disabled; going straight to implementation."
)


@dataclass(frozen=True)
class _Route:
    """What one `DECOMPOSE` setting greets the issue with, labels it, and dispatches it to."""

    decompose: bool
    greeting: str
    label: str
    owner: ModuleType
    handler_name: str


_ROUTES = (
    _Route(True, _DECOMPOSING_GREETING, _DECOMPOSING_LABEL, _decomposing, "_handle_decomposing"),
    _Route(False, _IMPLEMENTING_GREETING, _IMPLEMENTING_LABEL, _implementing, "_handle_implementing"),
)


class _StageDispatchRecorder:
    """Stand in for a stage handler and capture what the issue already
    carried at the moment pickup dispatched it."""

    def __init__(self, github, issue_number: int) -> None:
        self._github = github
        self._issue_number = issue_number
        self.calls: list = []
        self.labels: list = []
        self.state: dict = {}

    def __call__(self, gh, spec, issue, **_route) -> None:
        self.calls.append((gh, spec, issue))
        self.labels = list(self._github.label_history)
        self.state = dict(self._github.pinned_data(self._issue_number))


class HandlePickupTest(unittest.TestCase, _PatchedWorkflowMixin):
    def test_decompose_off_routes_to_implementing(self) -> None:
        # Legacy path retained behind the DECOMPOSE kill switch: an
        # unlabeled issue still goes straight to implementing without a
        # decomposer round, so operators can disable decomposition without
        # redeploying old binaries.
        gh = FakeGitHubClient()
        issue = make_issue(1)
        gh.add_issue(issue)

        with patch.object(config, _DECOMPOSE_CONFIG, False):
            mocks = self._run(
                lambda: pickup._handle_pickup(gh, _TEST_SPEC, issue),
                run_agent=_agent(last_message=_CLARIFICATION_MESSAGE),
                has_new_commits=False,
            )

        self.assertTrue(
            any(":robot: orchestrator picking this up" in body
                for _, body in gh.posted_comments)
        )
        # Pickup flips the label to implementing; downstream handler may park
        # on awaiting_human but does not re-label.
        self.assertEqual(gh.label_history[0], (1, _IMPLEMENTING_LABEL))
        self.assertIn("created_at", gh.pinned_data(1))
        # _handle_implementing was actually entered (codex spawned).
        mocks["run_agent"].assert_called_once()

    def test_nonallowed_author_is_skipped(self) -> None:
        # A populated ALLOWED_ISSUE_AUTHORS allowlist must drop unlabeled
        # issues from outside that list silently -- no comment, no label,
        # no pinned state. This is the abuse guard: a stranger filing
        # issues on a public repo cannot make the orchestrator spawn agents.
        gh = FakeGitHubClient()
        issue = make_issue(1, author="stranger")
        gh.add_issue(issue)

        with patch.object(config, _ALLOWLIST_CONFIG, ("geserdugarov",)):
            mocks = self._run(
                lambda: pickup._handle_pickup(gh, _TEST_SPEC, issue),
                run_agent=_agent(last_message="should not run"),
                has_new_commits=False,
            )

        self.assertEqual(gh.posted_comments, [])
        self.assertEqual(gh.label_history, [])
        self.assertEqual(gh.pinned_data(1), {})
        mocks["run_agent"].assert_not_called()

    def test_pickup_proceeds_for_allowed_author(self) -> None:
        # Sanity: when the author IS in the list, pickup behaves exactly
        # like the unguarded path -- this guard is purely a triage filter.
        gh = FakeGitHubClient()
        issue = make_issue(1, author="alice")
        gh.add_issue(issue)

        with patch.object(config, _ALLOWLIST_CONFIG, ("alice", "bob")), \
             patch.object(config, _DECOMPOSE_CONFIG, False):
            self._run(
                lambda: pickup._handle_pickup(gh, _TEST_SPEC, issue),
                run_agent=_agent(last_message=_CLARIFICATION_MESSAGE),
                has_new_commits=False,
            )

        self.assertIn((1, _IMPLEMENTING_LABEL), gh.label_history)
        self.assertIn("created_at", gh.pinned_data(1))

    def test_pickup_matches_author_case_insensitively(self) -> None:
        # GitHub logins are case-insensitive: "Alice" and "alice" resolve
        # to the same account. The allowlist must accept either casing on
        # both sides so a maintainer's mixed-case configuration doesn't
        # silently reject legitimate issues.
        gh = FakeGitHubClient()
        issue = make_issue(1, author="Alice")
        gh.add_issue(issue)

        with patch.object(config, _ALLOWLIST_CONFIG, ("alice",)), \
             patch.object(config, _DECOMPOSE_CONFIG, False):
            self._run(
                lambda: pickup._handle_pickup(gh, _TEST_SPEC, issue),
                run_agent=_agent(last_message=_CLARIFICATION_MESSAGE),
                has_new_commits=False,
            )

        self.assertIn((1, _IMPLEMENTING_LABEL), gh.label_history)

    def test_empty_allowlist_lets_anyone_through(self) -> None:
        # An empty tuple disables the filter; startup refuses to run on one,
        # so this is the pickup rule on its own.
        gh = FakeGitHubClient()
        issue = make_issue(1, author="random-user")
        gh.add_issue(issue)

        with patch.object(config, _ALLOWLIST_CONFIG, ()), \
             patch.object(config, _DECOMPOSE_CONFIG, False):
            self._run(
                lambda: pickup._handle_pickup(gh, _TEST_SPEC, issue),
                run_agent=_agent(last_message=_CLARIFICATION_MESSAGE),
                has_new_commits=False,
            )

        self.assertIn((1, _IMPLEMENTING_LABEL), gh.label_history)


class PickupOwnerPatchTest(unittest.TestCase):
    """Either `DECOMPOSE` setting goes through the one start, which publishes
    that route's greeting, label, and anchors before its stage runs; the stage
    handler is read off its owning module, so a patch there intercepts the
    dispatch."""

    def test_each_route_dispatches_after_publishing(self) -> None:
        for route in _ROUTES:
            with self.subTest(label=route.label):
                self._assert_route(route)

    def _assert_route(self, route: _Route) -> None:
        github = FakeGitHubClient()
        issue = make_issue(_ISSUE_NUMBER)
        github.add_issue(issue)
        recorder = _StageDispatchRecorder(github, _ISSUE_NUMBER)

        with patch.object(config, _DECOMPOSE_CONFIG, route.decompose), \
             patch.object(pickup, _START, wraps=pickup._start) as start, \
             patch.object(route.owner, route.handler_name, recorder):
            pickup._handle_pickup(github, _TEST_SPEC, issue)
            start.assert_called_once()

        # The stage runs in the same tick, and only once the label and the
        # anchors it reads back are already durable on the issue.
        self.assertEqual(recorder.calls, [(github, _TEST_SPEC, issue)])
        self.assertEqual(recorder.labels, [(_ISSUE_NUMBER, route.label)])
        self._assert_anchored(issue, recorder.state, route.greeting)

    def _assert_anchored(self, issue, state: dict, greeting: str) -> None:
        greeted = [
            comment.id for comment in issue.comments
            if comment.body.split("\n\n")[0] == greeting
        ]
        self.assertEqual(len(greeted), 1)
        self.assertEqual(state.get("pickup_comment_id"), greeted[0])
        self.assertIn("user_content_hash", state)
        self.assertIn("created_at", state)
        # The reply boundary stands on the pickup, since nothing on the thread
        # is a reply to anything, and no delivery is recorded: nothing on it
        # is delivered until the stage's first prompt records what it quoted.
        self.assertEqual(state.get("last_action_comment_id"), greeted[0])
        self.assertNotIn("delivered_after_comment_id", state)
        self.assertNotIn("delivered_through_comment_id", state)


if __name__ == "__main__":
    unittest.main()
