# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Composition root for the in-memory GitHub client."""
from __future__ import annotations

from collections.abc import Iterable
from itertools import count

from tests.support.github import (
    issues as issue_service,
    pinned_edits as pinned_service,
    pr_service as pull_service,
    pr_views as pull_views,
    verification_service as pull_evidence,
)
from tests.support.github.comment_ids import _FIRST_COMMENT_ID, _CommentIdAllocator
from tests.support.github.models import DEFAULT_BOT_LOGIN, FakeIssue
from tests.support.github.state import (
    _FakeEventHistory,
    _FakeIssueHistory,
    _FakePinnedFailures,
    _FakePullHistory,
    _FakePullState,
)

# The id GitHub assigned the repository a fake stands in for, unless a test
# names one: what writer claims are keyed on, where the name is not.
_DEFAULT_REPO_ID = 1


class _IssueViews(
    issue_service._IssueHistoryView,
    issue_service._EventHistoryView,
):
    """Combine issue-facing history views."""


class _IssueServices(
    issue_service._IssueService,
    issue_service._WorkflowStateService,
    issue_service._IssueCommentService,
):
    """Combine issue operations behind one inheritance branch."""


class _IssueClient(_IssueViews, _IssueServices, pinned_service._PinnedEditService):
    """Compose the complete issue-side fake surface."""


class _PullViews(
    pull_views._PullHistoryView,
    pull_views._PullStateView,
):
    """Combine pull-request state and history views."""


class _PullServices(
    pull_service._PullCreationService,
    pull_service._PullStatusService,
    pull_service._PullFeedbackService,
):
    """Combine pull-request operations behind one inheritance branch."""


class _PullClient(_PullViews, _PullServices, pull_evidence._PullEvidenceService):
    """Compose the complete pull-request-side fake surface."""


class FakeGitHubClient(_IssueClient, _PullClient, _CommentIdAllocator):
    """In-memory stand-in for orchestrator.github.client.GitHubClient."""

    def __init__(
        self,
        issues: Iterable[FakeIssue] = (),
        *,
        repo_slug: str = "chippingway/chipping-orchestrator",
        repo_id: int = _DEFAULT_REPO_ID,
        stale_label_cache: bool = False,
        bot_login: str | None = DEFAULT_BOT_LOGIN,
    ) -> None:
        self._repo_slug = repo_slug
        self._repo_id = repo_id
        self._bot_login = bot_login
        self._stale_label_cache = stale_label_cache
        self._pollable_calls = 0
        self._issues = {issue.number: issue for issue in issues}
        self._pinned = {}
        self._pinned_failures = _FakePinnedFailures()
        # The highest comment id this client has minted, on any thread. A
        # plain counter rather than an iterator because the thread's own
        # comments move it too: ids ascend across a whole thread on GitHub,
        # so a seeded reply above this mark pushes the next minted id past it.
        self._comment_id = _FIRST_COMMENT_ID
        self._pr_id = count(start=1)
        self._next_issue_number = count(
            start=max(self._issues, default=0) + 100,
        )
        self._issue_history = _FakeIssueHistory()
        self._event_history = _FakeEventHistory()
        self._pull_history = _FakePullHistory()
        self._pull_state = _FakePullState()
        # The events this client's process noted owing, as the real client keeps them (`workflow/engine/owed_events`);
        # a test restarting the process empties it.
        self.owed_events: set[tuple] = set()

    @property
    def bot_login(self) -> str | None:
        """The account this client's authorship comparisons are made against, read-only as the real client's is.

        The child issues, issue comments, pinned records, developer reports,
        and verification artifacts the fake opens or posts are authored by it;
        a pull-request conversation comment is posted under the default login
        whatever this is. None stands in for a client that knows no login.
        """
        return self._bot_login

    @property
    def repo_slug(self) -> str:
        """The repository this client stands in for, as `owner/name`."""
        return self._repo_slug

    @property
    def repo_id(self) -> int:
        """The numeric id of the repository this client stands in for.

        The real client's identity that no rename changes, so a test that
        renames a repository gives two fakes one id under two names.
        """
        return self._repo_id

    def is_own_repository(self, full_name: str | None) -> bool:
        """Whether `full_name` names the repository this client is for.

        The same surface the real client publishes, and readers deciding
        whether a pull request's head is one of THIS repository's ask it here
        -- so a fork's pull request, which carries the same ref names over the
        same commits, is told apart by the one fact that differs. Matched
        case-insensitively for the reason the real one is: owner and repository
        names are case-insensitive on GitHub, so the same repository can be
        spelled two ways across a configuration and an answer.
        """
        if not full_name:
            return False
        return full_name.casefold() == self._repo_slug.casefold()
