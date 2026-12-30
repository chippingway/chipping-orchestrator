# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a terminal pull request already published the commit an artifact holds.

A pull request closed without merging accounts for a commit as a merged one
does -- rejected work is still published work. What else can account for one is
in `docs/security.md#scheduled-artifact-reclamation`.
"""
from __future__ import annotations

import logging

from orchestrator.git.worktrees.models import Retention, RetentionReason
from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.github.client import GitHubClient

log = logging.getLogger("orchestrator.worktree_lifecycle")

_OPEN_PULL_REQUEST = "open"


def _commit_accounting(
    gh: GitHubClient, branch: str, head_sha: str,
) -> tuple[Retention, ...]:
    """Whether a terminal pull request exactly accounts for one commit.

    A lookup that fails answers `PULL_REQUEST_UNREADABLE`. A pull request still
    open keeps it too -- the open-pull-request claim asked earlier should have
    caught it, and a disagreement between two readings of the same remote is
    not something to resolve in favour of deleting.
    """
    try:
        return _carrying_pull_request(gh, branch, head_sha)
    except Exception:
        log.warning(
            "the pull requests carrying %s on %r could not be read while "
            "classifying artifacts", head_sha, branch, exc_info=True,
        )
        return (Retention(
            RetentionReason.PULL_REQUEST_UNREADABLE, branch,
        ),)


def _carrying_pull_request(
    gh: GitHubClient, branch: str, head_sha: str,
) -> tuple[Retention, ...]:
    """The accounting itself, inside the boundary that owns its failures.

    The pull request comes back lazy, so reading its state is another request
    that can fail.
    """
    accounted = gh.find_pr_for_commit(branch=branch, head_sha=head_sha)
    if accounted is _pr_reads.PR_LOOKUP_UNREADABLE:
        return (Retention(
            RetentionReason.PULL_REQUEST_UNREADABLE, branch,
        ),)
    if accounted is None:
        return (Retention(RetentionReason.UNACCOUNTED_COMMITS, branch),)
    if gh.pr_state(accounted) == _OPEN_PULL_REQUEST:
        return (Retention(RetentionReason.OPEN_PULL_REQUEST, branch),)
    return ()
