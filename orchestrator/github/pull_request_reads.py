# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Pull-request status, branch lookup, and commit-pinned publication proofs.

An unreadable lookup is not an absent publication. What a recovery told
"absent" would do to work that already landed, and why a pull request no longer
open still answers for a commit, are in
`docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable

from github import GithubException
from github.PullRequest import PullRequest

from orchestrator.github.pinned_comments import GitHubStateMixin

log = logging.getLogger("orchestrator.github")


_ISSUE_STATE_OPEN = "open"
_ISSUE_STATE_CLOSED = "closed"
# What a lookup asks for when a PR that is no longer open is still the answer.
_ISSUE_STATE_ALL = "all"


class _UnreadablePrLookup:
    """What the commit-pinned lookup answers when GitHub refused a request it rests on."""

    def __repr__(self) -> str:
        return "PR_LOOKUP_UNREADABLE"


PR_LOOKUP_UNREADABLE = _UnreadablePrLookup()


def pr_has_label(pr: PullRequest, label_name: str) -> bool:
    """Return whether a pull request has a case-insensitive label name."""
    wanted_label = (label_name or "").lower()
    return any(
        ((getattr(label, "name", "") or "").lower() == wanted_label)
        for label in (pr.labels or [])
    )


def _pr_carries_commit(pr: PullRequest, head_sha: str) -> bool | None:
    """Whether `head_sha` is one of the commits this pull request is made of.

    The head is checked first because it is free and answers the ordinary case.
    A human's push or base merge moves it off a commit the pull request still
    carries, so the commit list decides the rest. None where GitHub refused
    that list.
    """
    if getattr(pr.head, "sha", None) == head_sha:
        return True
    try:
        return any(commit.sha == head_sha for commit in pr.get_commits())
    except GithubException as error:
        log.warning(
            "could not read the commits of PR #%s (HTTP %s): %s",
            pr.number, error.status, error.data,
        )
        return None


def pr_state(pr: PullRequest) -> str:
    """Return ``merged``, ``closed``, or ``open`` for a pull request."""
    if pr.merged:
        return "merged"
    if pr.state == "closed":
        return "closed"
    return _ISSUE_STATE_OPEN


def pr_is_mergeable(pr: PullRequest) -> bool | None:
    """Refresh a lazily-computed mergeable field once when needed."""
    if pr.mergeable is None:
        try:
            pr.update()
        except GithubException:
            return None
    return pr.mergeable


class GitHubPullRequestReads(GitHubStateMixin):
    """Repository pull-request enumeration and proofs that a commit is already published."""

    def find_open_pr(
        self,
        *,
        branch: str,
        base: str | None = None,
    ) -> PullRequest | None:
        """Return an open PR for the repository-owned head branch.

        `base` narrows the search to pull requests targeting one branch, for a
        caller choosing the thread it would push onto. Omitting it searches
        every base, for one asking whether ANYBODY is still standing on this
        branch: a pull request a human retargeted is still open on this head.
        """
        return next(iter(self._branch_pulls(
            branch, base, state=_ISSUE_STATE_OPEN,
        )), None)

    def find_pr_for_commit(
        self,
        *,
        branch: str,
        head_sha: str,
        base: str | None = None,
    ) -> PullRequest | _UnreadablePrLookup | None:
        """Return the PR for this head branch that carries `head_sha`, any state.

        A branch name is reused across an issue's lifetime, so any state is safe
        to answer with only because the commit narrows it back. CARRIES the
        commit, not "is currently on it" (`_pr_carries_commit`).

        `PR_LOOKUP_UNREADABLE` when GitHub refused the listing before its end, or
        a candidate's commit list, and the walk found no pull request carrying
        the commit. A match is returned as it is reached, so a failure behind it
        loses nothing.

        `base` narrows the search the way it does for `find_open_pr`, and is
        omitted by a caller asking whether GitHub holds this commit at all.
        """
        try:
            return self._scan_prs_for_commit(branch, base, head_sha)
        except GithubException as error:
            log.warning(
                "could not list the pull requests on %s (HTTP %s): %s",
                branch, error.status, error.data,
            )
            return PR_LOOKUP_UNREADABLE

    def iter_open_prs(self) -> Iterable[PullRequest]:
        """Yield every open pull request regardless of head branch."""
        yield from self.repo.get_pulls(state=_ISSUE_STATE_OPEN)

    def get_pr(self, pr_number: int) -> PullRequest:
        """Return one pull request by repository number."""
        return self.repo.get_pull(pr_number)

    def _scan_prs_for_commit(
        self, branch: str, base: str | None, head_sha: str,
    ):
        """Walk this branch's pull requests for one carrying `head_sha`."""
        unreadable = False
        for pull_request in self._branch_pulls(
            branch, base, state=_ISSUE_STATE_ALL,
        ):
            carries = _pr_carries_commit(pull_request, head_sha)
            if carries:
                return pull_request
            unreadable = unreadable or carries is None
        return PR_LOOKUP_UNREADABLE if unreadable else None

    def _branch_pulls(
        self, branch: str, base: str | None, *, state: str,
    ) -> Iterable[PullRequest]:
        """The pull requests on one repository-owned head branch.

        A caller that named no `base` leaves the filter off the query, since one
        spelled as "" would be a base no pull request targets.
        """
        owner_login = self.repo.owner.login
        query = {"state": state, "head": f"{owner_login}:{branch}"}
        if base is not None:
            query["base"] = base
        return self.repo.get_pulls(**query)
