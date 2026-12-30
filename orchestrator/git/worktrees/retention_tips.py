# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Why an artifact branch tip must remain after its issue has ended.

Publication identity, base containment, and ended pull-request accounting
prove where a commit survives; failed reads retain the branch. The gates they
answer are in `docs/configuration.md#cadence-and-budgets` ("What clears
a candidate, and what keeps it").
"""
from __future__ import annotations

from itertools import chain

from orchestrator.git.worktrees import commit_claims, tip_evidence as _tip_evidence
from orchestrator.git.worktrees.candidates import IssueArtifacts
from orchestrator.git.worktrees.models import (
    BranchTip,
    ProbeAnswer,
    Retention,
    RetentionReason,
)
from orchestrator.github.client import GitHubClient


def _tip_retentions(
    gh: GitHubClient,
    artifacts: IssueArtifacts,
    base: BranchTip,
    branch: str,
    tip_sha: str,
) -> tuple[Retention, ...]:
    """Why one commit an artifact is holding may not go with it.

    The remote is asked first, and asked whatever the base says.

    An answer that disagrees with the local tip ends it. The two disagreeing
    is divergence nothing here can explain: the branch was moved
    locally, or the remote moved on since it was pushed, and either way the
    commits on one side are not the commits on the other.

    A branch the remote does not carry is not divergence and does not end it.
    It is the ordinary shape of a finished issue -- the head branch of a
    merged pull request is deleted there -- so the question passes to the
    base, and from the base to the pull request that carried the commit.
    """
    published = _tip_evidence._published_tip(artifacts.spec, branch)
    if published.answer is ProbeAnswer.UNREADABLE:
        return (Retention(RetentionReason.REMOTE_UNREADABLE, branch),)
    if published.answer is ProbeAnswer.CONFIRMED and published.sha != tip_sha:
        return (Retention(RetentionReason.REMOTE_DIVERGENCE, branch),)
    contained = _tip_evidence._base_contains(artifacts.spec, base, tip_sha)
    if contained is ProbeAnswer.CONFIRMED:
        return ()
    if contained is ProbeAnswer.UNREADABLE:
        return (Retention(RetentionReason.BASE_UNREADABLE, branch),)
    return commit_claims._commit_accounting(gh, branch, tip_sha)


def _branch_retentions(
    gh: GitHubClient,
    artifacts: IssueArtifacts,
    base: BranchTip,
    branch: str,
    tip: BranchTip,
) -> tuple[Retention, ...]:
    """Why one of this issue's branches may not be deleted, if it may not.

    A branch that has gone from BOTH hosts since the scan named it gives no
    reason: there is nothing left to delete.
    """
    if tip.answer is ProbeAnswer.UNREADABLE:
        return (Retention(RetentionReason.BRANCH_UNREADABLE, branch),)
    if tip.answer is ProbeAnswer.REFUTED:
        return ()
    return _tip_retentions(gh, artifacts, base, branch, tip.sha)


def _branch_tip(artifacts: IssueArtifacts, branch: str) -> BranchTip:
    """The commit one of this issue's branches stands on, wherever it stands.

    The clone's own ref first, then the copy the remote carries, which is an
    artifact of this issue as the local one was. A reading that failed on
    either side comes back as a tip that could not be read.
    """
    tip = _tip_evidence._local_branch_tip(artifacts.spec, branch)
    if tip.answer is not ProbeAnswer.REFUTED:
        return tip
    return _tip_evidence._published_tip(artifacts.spec, branch)


def _branch_reasons(
    gh: GitHubClient,
    artifacts: IssueArtifacts,
    base: BranchTip,
    tips: tuple[BranchTip, ...],
) -> tuple[Retention, ...]:
    """Every reason this issue's branches give, in the order they were named."""
    return tuple(chain.from_iterable(
        _branch_retentions(gh, artifacts, base, branch, tip)
        for branch, tip in zip(artifacts.branches, tips)
    ))
