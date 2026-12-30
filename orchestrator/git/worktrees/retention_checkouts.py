# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Identity, cleanliness, and surviving-commit proofs for one checkout.

The ownership check gates all content reads, so a clean foreign checkout can
never supply evidence for deleting another issue's work. The gates these proofs
answer are in `docs/configuration.md#cadence-and-budgets` ("What clears
a candidate, and what keeps it").
"""
from __future__ import annotations

from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from orchestrator.git.worktrees import (
    evidence,
    retention_tips as _retention_tips,
    tip_evidence as _tip_evidence,
)
from orchestrator.git.worktrees.candidates import IssueArtifacts
from orchestrator.git.worktrees.models import (
    BranchTip,
    ProbeAnswer,
    Retention,
    RetentionReason,
)
from orchestrator.github.client import GitHubClient

# What each answer about the checkout costs, as the reason it is kept for.
# `CONFIRMED` is absent from every table here on purpose: it is the only answer
# that costs nothing, so a lookup that misses is the checkout passing.
_IDENTITY_REASONS = MappingProxyType({
    ProbeAnswer.UNREADABLE: RetentionReason.CHECKOUT_UNREADABLE,
    ProbeAnswer.REFUTED: RetentionReason.FOREIGN_CHECKOUT,
})

_CLEANLINESS_REASONS = MappingProxyType({
    ProbeAnswer.UNREADABLE: RetentionReason.WORKTREE_UNREADABLE,
    ProbeAnswer.REFUTED: RetentionReason.WORKTREE_DIRTY,
})

# What a tree hiding files under its own ignore rules costs. Apart from the
# table above because what an operator does with it differs: `git status` shows
# them nothing, and what they have to go and look at is what the rules cover.
_HIDDEN_REASONS = MappingProxyType({
    ProbeAnswer.UNREADABLE: RetentionReason.WORKTREE_UNREADABLE,
    ProbeAnswer.REFUTED: RetentionReason.WORKTREE_IGNORED,
})


class _CheckoutReads(NamedTuple):
    """The three readings one checkout's commit proof is measured against."""

    base: BranchTip
    tips: tuple[BranchTip, ...]
    head: BranchTip


def _checkout_retentions(
    artifacts: IssueArtifacts, worktree: Path,
) -> tuple[Retention, ...]:
    """Why one of this issue's checkouts may not be removed, if it may not."""
    kept_for = _checkout_reason(artifacts, worktree)
    if kept_for is None:
        return ()
    return (Retention(kept_for, str(worktree)),)


def _checkout_reason(
    artifacts: IssueArtifacts, worktree: Path,
) -> RetentionReason | None:
    """The first thing about this checkout that keeps it, if anything does.

    Three reads in the order they may be spent, each skipped once one before
    it has refused.
    """
    identity = evidence._checkout_identity(
        artifacts.spec, artifacts.issue_number, worktree,
    )
    kept_for = _IDENTITY_REASONS.get(identity)
    if kept_for is not None:
        return kept_for
    kept_for = _CLEANLINESS_REASONS.get(evidence._clean_worktree(worktree))
    if kept_for is not None:
        return kept_for
    return _HIDDEN_REASONS.get(evidence._nothing_ignored(worktree))


def _checkout_tip_retentions(
    gh: GitHubClient,
    artifacts: IssueArtifacts,
    worktree: Path,
    reads: _CheckoutReads,
) -> tuple[Retention, ...]:
    """Why the commit one checkout stands on may not be removed with it.

    A commit one of this issue's reported branches is standing on needs
    nothing further: that branch is proven on its own terms, and whichever way
    its verdict goes the checkout is not the only thing holding the commit.
    Equality is the whole of that test -- a HEAD somewhere further back in a
    branch's history is not something this establishes cheaply, and it goes on
    to the proof.

    A HEAD that names no commit, is on no branch, or would not read is a checkout
    nothing could be established about. What is left runs the proof a branch
    runs, on the branch HEAD is on, so a rejected issue reported as a checkout
    alone reaches the same pull request as one reported as a branch.
    """
    on_branch, branch = evidence._head_ref(worktree)
    answers = (reads.head.answer, on_branch)
    if any(answer is not ProbeAnswer.CONFIRMED for answer in answers):
        return (Retention(
            RetentionReason.CHECKOUT_UNREADABLE, str(worktree),
        ),)
    if any(tip.sha == reads.head.sha for tip in reads.tips):
        return ()
    return _retention_tips._tip_retentions(
        gh, artifacts, reads.base, branch, reads.head.sha,
    )


def _checkout_head(
    worktree: Path, kept: tuple[Retention, ...],
) -> BranchTip:
    """The commit one checkout stands on, when it is worth resolving.

    Answered as the read that established nothing where it is not taken at
    all: a checkout something about the tree itself already refuses.
    """
    if kept:
        return BranchTip(answer=ProbeAnswer.UNREADABLE)
    return _tip_evidence._checkout_tip(worktree)


def _checkout_reading(
    gh: GitHubClient,
    artifacts: IssueArtifacts,
    worktree: Path,
    base: BranchTip,
    tips: tuple[BranchTip, ...],
) -> tuple[tuple[Retention, ...], BranchTip]:
    """One checkout's whole answer: why it is kept, and what it is holding."""
    kept = _checkout_retentions(artifacts, worktree)
    head = _checkout_head(worktree, kept)
    if kept:
        return kept, head
    return _checkout_tip_retentions(
        gh, artifacts, worktree, _CheckoutReads(base, tips, head),
    ), head
