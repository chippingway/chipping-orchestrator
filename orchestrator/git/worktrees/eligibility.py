# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Classify discovered artifacts without changing issues, refs, or checkouts.

Issue state, pinned-record admission, and open pull requests are checked
before artifact content, and any of them keeps the candidate on its own. What
clears one is in `docs/security.md#scheduled-artifact-reclamation`."""
from __future__ import annotations

from itertools import chain

from orchestrator.git.worktrees import (
    claims,
    retention_checkouts as _retention_checkouts,
    retention_tips as _retention_tips,
    tip_evidence as _tip_evidence,
)
from orchestrator.git.worktrees.candidates import IssueArtifacts
from orchestrator.git.worktrees.models import (
    ArtifactVerdict,
    BranchTip,
    ProbeAnswer,
    ProvenTip,
    Retention,
    RetentionReason,
)
from orchestrator.github.client import GitHubClient


def _proven_tips(
    artifacts: IssueArtifacts,
    heads: tuple[BranchTip, ...],
    tips: tuple[BranchTip, ...],
) -> tuple[ProvenTip, ...]:
    """Every commit this reading found an artifact of this issue standing on.

    In the artifacts' own order, the checkouts first. An artifact that has gone
    since the scan named it, or whose tip would not read, contributes nothing.
    """
    return tuple(
        ProvenTip(str(worktree), head.sha)
        for worktree, head in zip(artifacts.worktrees, heads)
        if head.answer is ProbeAnswer.CONFIRMED
    ) + tuple(
        ProvenTip(branch, tip.sha)
        for branch, tip in zip(artifacts.branches, tips)
        if tip.answer is ProbeAnswer.CONFIRMED
    )


def _artifact_reading(
    gh: GitHubClient, artifacts: IssueArtifacts,
) -> tuple[tuple[Retention, ...], tuple[ProvenTip, ...]]:
    """What the artifacts say: why they are kept, and what they are holding.

    Every side is read even when one of them already refuses, because what an
    operator is being handed is a list of what to go and look at.

    The tips come back beside the reasons because they are the same readings:
    read a second time, one could be a commit an agent made since.
    """
    if not artifacts.worktrees and not artifacts.branches:
        return (), ()
    base = _tip_evidence._published_tip(
        artifacts.spec, artifacts.spec.base_branch,
    )
    tips = tuple(
        _retention_tips._branch_tip(artifacts, branch) for branch in artifacts.branches
    )
    return _read_artifacts(gh, artifacts, base, tips)


def _read_artifacts(
    gh: GitHubClient,
    artifacts: IssueArtifacts,
    base: BranchTip,
    tips: tuple[BranchTip, ...],
) -> tuple[tuple[Retention, ...], tuple[ProvenTip, ...]]:
    """The reading itself, once the base and the branch tips are established.

    Checkout reasons come before branch ones, in the artifacts' own order.
    """
    readings = tuple(
        _retention_checkouts._checkout_reading(gh, artifacts, worktree, base, tips)
        for worktree in artifacts.worktrees
    )
    return (
        tuple(chain.from_iterable(kept for kept, _head in readings))
        + _retention_tips._branch_reasons(gh, artifacts, base, tips),
        _proven_tips(artifacts, tuple(head for _kept, head in readings), tips),
    )


def _classify_artifacts(
    gh: GitHubClient, artifacts: IssueArtifacts,
) -> ArtifactVerdict:
    """Whether one discovered candidate's artifacts may be reclaimed.

    The pinned state is read after the ending is established rather than
    beside the issue: it costs a comment listing, which an issue still running
    never needs.
    """
    issue = claims._fetched_issue(gh, artifacts.issue_number)
    if issue is None:
        return ArtifactVerdict(artifacts, (Retention(
            RetentionReason.ISSUE_UNREADABLE, f"#{artifacts.issue_number}",
        ),))
    ended = claims._terminal_retentions(issue, artifacts.issue_number)
    if ended:
        return ArtifactVerdict(artifacts, ended)
    state = claims._read_state(gh, issue, artifacts.issue_number)
    if isinstance(state, Retention):
        return ArtifactVerdict(artifacts, (state,))
    claimed = claims._open_pull_request_retentions(
        gh, artifacts.spec, artifacts.issue_number, artifacts.branches, state,
    )
    if claimed:
        return ArtifactVerdict(artifacts, claimed)
    return _artifact_verdict(gh, artifacts)


def _artifact_verdict(
    gh: GitHubClient, artifacts: IssueArtifacts,
) -> ArtifactVerdict:
    """The verdict the artifacts' own reading comes to, once the issue's claims clear.

    The verdict carries one half of that reading: a candidate is cleared for
    exactly the commits it was found holding, and one that is kept hands over
    no proof.
    """
    kept, proven = _artifact_reading(gh, artifacts)
    if kept:
        return ArtifactVerdict(artifacts, kept)
    return ArtifactVerdict(artifacts, proven=proven)
