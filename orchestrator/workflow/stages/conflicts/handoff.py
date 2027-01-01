# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The move a counted round owes `validating`, made recoverable across its relabel.

The round is written with the head it hands on, ahead of the relabel, and that
claim comes off in a write behind it. What each order costs a crash, and what else
drops the claim, is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
("Content updates onto the pull request this stage already has").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.worktrees import creation as _worktree_creation, paths as _worktree_paths
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.auto_rebase import handed_claim as _handed_claim
from orchestrator.workflow.stages.conflicts import models as _models
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_HEAD = "HEAD"


def _writes_the_count(ctx: _models._ConflictContext, sha: str | None) -> None:
    """Write the counted round and the head it hands on, ahead of the move it pays for.

    A round with no head to name hands on without a claim, since one nothing
    can be compared against could only ever be dropped.
    """
    if sha:
        ctx.state.set(_handed_claim._CONFLICT_HANDED_SHA, sha)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _moves_on(ctx: _models._ConflictContext) -> None:
    """Move the label the written round paid for, then drop the claim it was written with.

    The checkout is proven the issue's own first (`creation._proven_checkout`),
    raising `naming.BranchRefused` with the label and the claim as they stand.
    """
    worktree = _worktree_paths._worktree_path(ctx.spec, ctx.issue.number)
    _worktree_creation._proven_checkout(ctx.spec, ctx.issue.number, worktree, rebasing=True)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    _handed_claim._retires_the_claim(ctx.gh, ctx.issue, ctx.state)


def _makes_the_owed_move(
    ctx: _models._ConflictContext, sync: _models._WorktreeSync,
) -> bool:
    """Make the move a counted round wrote down and never made; True where this tick ends on it.

    In sync with the remote and standing on the head the claim names, or not
    at all: the round is already counted, so all that is owed is the label,
    and only over the checkout the round handed on. A checkout out of step
    with its remote, or PROVED to be on another commit, drops the claim with
    the next write and lets the tick carry on, as does a claim
    too damaged to name a commit.

    A head nothing could prove is neither, and holds the tick with the claim
    in place. So does a checkout standing on that head but no longer proven the
    issue's own, which raises `naming.BranchRefused`.
    """
    recorded = ctx.state.get(_handed_claim._CONFLICT_HANDED_SHA)
    if recorded is None:
        return False
    handed = _formats.as_hex(recorded, _formats.COMMIT_LENGTHS)
    if not handed or sync.ahead or sync.behind:
        ctx.state.set(_handed_claim._CONFLICT_HANDED_SHA, None)
        return False
    proved = _measurement_commits._prove_candidate_commit(sync.worktree, _HEAD)
    if not proved.is_frozen:
        log.warning(
            "issue=#%d resolving_conflict: could not prove the head the round "
            "that handed %s on stands on; holding its move for a tick that can",
            ctx.issue.number, handed[:8],
        )
        return True
    if proved.sha != handed:
        log.error(
            "issue=#%d stands on %s rather than %s, the head its counted round "
            "handed on; dropping the move it owed",
            ctx.issue.number, proved.sha, handed,
        )
        ctx.state.set(_handed_claim._CONFLICT_HANDED_SHA, None)
        return False
    log.info(
        "issue=#%d resolving_conflict: the round that handed %s on is counted "
        "and its move to validating never landed; making it",
        ctx.issue.number, handed[:8],
    )
    _worktree_creation._proven_checkout(ctx.spec, ctx.issue.number, sync.worktree, rebasing=True)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    _handed_claim._retires_the_claim(ctx.gh, ctx.issue, ctx.state)
    return True


def _standing_on(
    ctx: _models._ConflictContext, worktree: Path, recorded: str,
) -> bool:
    """Whether this checkout is proved to stand on the commit a record names; a head nothing could prove is not."""
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    if proved.is_frozen and proved.sha == recorded:
        return True
    log.error(
        "issue=#%d stands on %s rather than %s, the head this stage recorded; "
        "handing nothing on over it",
        ctx.issue.number, proved.sha or "an unreadable head", recorded,
    )
    return False
