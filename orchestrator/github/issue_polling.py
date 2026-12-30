# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one walk over a repository's issues that a tick is served from.

What each query asks for, and on which ticks, is in
`docs/state-machine.md#pollable-issues-and-finalization` ("Pollable issues and
finalization"). They all filter through one shared number set, because the
queries overlap and a stage handler dispatched twice against one issue in a
tick would act on a record it had just written itself.
"""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from github.GithubObject import _ValuedAttribute, is_undefined
from github.Issue import Issue
from github.IssuePullRequest import IssuePullRequest

from orchestrator import config
from orchestrator.github.issues import (
    _ISSUE_STATE_CLOSED,
    _ISSUE_STATE_OPEN,
    CLEANUP_ROUTE_LABELS,
    CLOSED_SWEEP_LABELS,
    issue_query_options,
)
from orchestrator.github.label_moves import GitHubLabelMoveMixin
from orchestrator.workflow.state import WorkflowLabel

SWEEP_LABELS: tuple[WorkflowLabel, ...] = (
    CLOSED_SWEEP_LABELS + CLEANUP_ROUTE_LABELS
)

# What a row carrying no PyGithub ``_pull_request`` slot at all reads as.
_NO_RECORDED_PULL_REQUEST = object()


def _is_pull_request(issue: Issue) -> bool:
    """Whether a listed row is a pull request, answered without completing it.

    The issue list endpoint puts a ``pull_request`` object on a pull request's
    row and leaves the key off a real issue's, and PyGithub keeps a key the
    payload never carried as ``NotSet``. Its public ``pull_request`` property
    reads ``NotSet`` as a field still to fetch, so asking it would spend one
    detail GET per open issue on a question the page already answered. On a
    list row the private slot is exact: ``NotSet`` is an issue, and a valued
    slot holds the pull-request object or ``None``.

    Anything else -- a row with no such slot, as a plain test double has, or a
    slot in a shape this PyGithub does not produce -- is asked through the
    public property, which is right on every object and only costlier on a
    PyGithub one.
    """
    recorded = getattr(issue, "_pull_request", _NO_RECORDED_PULL_REQUEST)
    if is_undefined(recorded):
        return False
    if isinstance(recorded, _ValuedAttribute):
        listed = recorded.value
        if listed is None or isinstance(listed, IssuePullRequest):
            return listed is not None
    return issue.pull_request is not None


def iter_new_non_pr_issues(
    issues: Iterable[Issue],
    seen_numbers: set[int],
) -> Iterable[Issue]:
    """Yield unseen non-PR issues while updating the shared number set."""
    for issue in issues:
        if not _is_pull_request(issue) and issue.number not in seen_numbers:
            seen_numbers.add(issue.number)
            yield issue


class GitHubIssuePollingMixin(GitHubLabelMoveMixin):
    """The repository-wide issue walk the concrete GitHub client exposes."""

    def list_pollable_issues(
        self,
        since: datetime | None = None,
    ) -> Iterable[Issue]:
        """Yield open issues, plus the closed ones a sweep still owes a pass.

        The closed ones come with the first call and every
        `CLOSED_ISSUE_SWEEP_EVERY_N_TICKS`-th one after it.
        """
        seen_numbers: set[int] = set()
        self._pollable_calls += 1
        yield from iter_new_non_pr_issues(
            self.repo.get_issues(
                **issue_query_options(
                    issue_state=_ISSUE_STATE_OPEN,
                    since=since,
                ),
            ),
            seen_numbers,
        )
        sweep_cadence = config.CLOSED_ISSUE_SWEEP_EVERY_N_TICKS
        if (
            sweep_cadence > 1
            and (self._pollable_calls - 1) % sweep_cadence != 0
        ):
            return
        yield from self._iter_closed_sweep_issues(since, seen_numbers)

    def _iter_closed_sweep_issues(
        self,
        since: datetime | None,
        seen_numbers: set[int],
    ) -> Iterable[Issue]:
        """Yield the closed issues still carrying a swept workflow label.

        A label GitHub refuses to look up is skipped for this pass alone.
        """
        for sweep_label in SWEEP_LABELS:
            label_object = self._cached_label(str(sweep_label))
            if label_object is None:
                continue
            yield from iter_new_non_pr_issues(
                self.repo.get_issues(
                    **issue_query_options(
                        issue_state=_ISSUE_STATE_CLOSED,
                        since=since,
                        label=label_object,
                    ),
                ),
                seen_numbers,
            )
