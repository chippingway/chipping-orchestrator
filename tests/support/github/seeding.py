# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One issue seeded on the in-memory client, and the queries a workflow test reads it back through.

Seeding goes through the client's `seed_state`, which posts no comment and
bypasses admission. A case that needs a pinned comment's real bytes, or a real
admission of one, builds its issue itself.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, NamedTuple

from orchestrator.github.pinned_state import PinnedState
from tests.support.github.client import FakeGitHubClient
from tests.support.github.factories import make_issue
from tests.support.github.models import FakeComment, FakeIssue

# The audit-record fields an event is named and attributed by.
_EVENT_NAME = "event"
_EVENT_ISSUE = "issue"


class IssueWorld(NamedTuple):
    """One issue on one in-memory client; every query reads this issue's share of the client alone.

    Immutable and unpacking as `github, issue`, so a fixture handing a world
    back serves a caller that takes the pair apart as well as one that queries it.
    """

    github: FakeGitHubClient
    issue: FakeIssue

    def pinned(self) -> dict[str, Any]:
        """A copy of the record pinned on the issue, empty where none is."""
        return self.github.pinned_data(self.issue.number)

    def state(self) -> PinnedState:
        """The pinned record as a stage handler is handed it."""
        return self.github.read_pinned_state(self.issue)

    def said(self) -> list[str]:
        """The body of every comment the client posted on the issue, oldest first."""
        return [body for number, body in self.github.posted_comments if number == self.issue.number]

    def events(self, name: str) -> list[dict]:
        """Every `name` event recorded for the issue, oldest first."""
        return [
            event for event in self.github.recorded_events
            if event[_EVENT_NAME] == name and event[_EVENT_ISSUE] == self.issue.number
        ]

    def relabels(self) -> list[str | None]:
        """Every workflow label the client wrote to the issue, oldest first; None for a cleared one."""
        return [label for number, label in self.github.label_history if number == self.issue.number]

    def assert_untouched(self, since: int) -> None:
        """Fail unless nothing was said on the issue, it was never relabeled, and no pinned write followed `since`.

        `since` is the client's `write_state_calls` read before the step under
        test. The count is the client's own, so a write to another issue on the
        same client fails this too.
        """
        touched = (self.github.write_state_calls - since, self.said(), self.relabels())
        if touched != (0, [], []):
            number = self.issue.number
            raise AssertionError(f"issue #{number} was touched: (pinned writes, said, relabels) = {touched}")


def seeded(
    number: int,
    *,
    label: str | None = None,
    comments: Iterable[FakeComment] = (),
    github: FakeGitHubClient | None = None,
    **state: Any,
) -> IssueWorld:
    """Issue `number`, wearing `label` and carrying `comments`, registered on `github` with `state` pinned on it.

    A fresh client where `github` is None. The pinned record is numbered above
    every comment the client can see, the ones handed in here included.
    """
    client = FakeGitHubClient() if github is None else github
    issue = make_issue(number, label=label, comments=comments)
    client.add_issue(issue)
    client.seed_state(issue, **state)
    return IssueWorld(client, issue)
