# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Settle a cancelled cycle's pull request, branches, snapshots, and child receipts.

The preserved publication is settled before adopting an unrecorded branch
obligation. Snapshot cleanup uses a fresh consumer scan, and publication
proof is repeated after the remaining obligations have been discharged. The
order and each step's reasons are in `docs/state-machine.md#stage-handlers`
("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import (
    client as _client,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.late_split import (
    models as _late_models,
    obligations as _obligations,
)
from orchestrator.workflow.stages.decomposition import (
    late_cancellation_pr as _late_cancellation_pr,
    late_cancellation_reading as _late_cancellation_reading,
    late_cancellation_state as _late_cancellation_state,
    late_cleanup as _late_cleanup,
    late_cleanup_reading as _late_cleanup_reading,
    late_cleanup_state as _late_cleanup_state,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan

log = logging.getLogger("orchestrator.workflow")


_BRANCH = _obligations.LateResourceKind.BRANCH


def _reconciled(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """Settle everything one cancelled cycle owes that can be settled now.

    Every step is idempotent. Where the record already says what this visit
    would say, what is skipped is the ledger write and the report, not the
    step: the plan pull request, for one, is asked again on every visit.
    """
    marked = _late_cancellation_state._marked(gh, issue, state, generation)
    reconciled = _late_cancellation_pr._plan_pr_settled(gh, issue, state, marked)
    owed = _superseded_branch(gh, spec, issue, state, reconciled)
    scan = _proof_scan(gh, issue, owed)
    settled = _late_cleanup._settle(gh, spec, issue, state, scan)
    return _late_cancellation_pr._reverified(
        gh, issue, state, _children_discharged(gh, issue, state, settled),
    )


def _children_discharged(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """Say on the ledger that the children this cycle made owe it nothing.

    Not one of them is touched on GitHub -- what moves is the parent's
    own account of what it made.
    """
    pending = _pending_children(generation)
    if not pending:
        return generation
    discharged = generation
    for target in pending:
        discharged = _late_cleanup_state._recorded(
            discharged, _obligations.LateResourceKind.CHILD, target,
            _obligations.LateResourceState.RECONCILED,
        )
    _late_cancellation_state._persisted(gh, issue, state, discharged)
    return discharged


def _pending_children(
    generation: _late_models.LateGeneration,
) -> tuple[str, ...]:
    """The child receipts this record has not yet said it owes nothing on."""
    if _late_cleanup_reading._unwritable(generation):
        return ()
    return tuple(
        entry.target
        for entry in generation.obligations.resources
        if entry.kind == _obligations.LateResourceKind.CHILD
        and entry.resource_state != _obligations.LateResourceState.RECONCILED
    )


def _superseded_branch(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """Take on the branch a supersession left behind but never wrote down.

    Only past the announcement's own receipt, only where the record names no
    branch in any state, and only once the held pull request is settled.
    A record that already names a branch is the ordinary case the
    reclamation owns, and re-recording a `reconciled` one as owed would ask
    the remote to delete it again.
    """
    if not generation.links_announced:
        return generation
    if _late_cleanup_reading._unwritable(generation) or _names_a_branch(generation):
        return generation
    if _late_cancellation_reading._owed_plan_pr(generation):
        log.warning(
            "issue=#%d was cancelled at its supersession and its held PR is "
            "not settled; leaving the branch that PR carries alone until it "
            "is", issue.number,
        )
        return generation
    branch = _naming._admitted_branch(state, spec, issue.number)
    if branch is None:
        log.warning(
            "issue=#%d was cancelled between the supersession of its held PR "
            "and the write that records the branch it superseded, and its "
            "record names no branch live work may use; taking no branch on "
            "and leaving every one for manual disposition", issue.number,
        )
        return generation
    log.warning(
        "issue=#%d was cancelled between the supersession of its held PR and "
        "the write that records the branch it superseded; taking %r on as "
        "owed rather than retiring over it", issue.number, branch,
    )
    owed = _late_cleanup_state._recorded(
        generation, _BRANCH, branch, _obligations.LateResourceState.PENDING,
    )
    _late_cancellation_state._persisted(gh, issue, state, owed)
    return owed


def _names_a_branch(generation: _late_models.LateGeneration) -> bool:
    """Whether this record already holds the superseded branch, any state."""
    return any(entry.kind == _BRANCH for entry in generation.obligations.resources)


def _proof_scan(
    gh: _client.GitHubClient,
    issue: Issue,
    generation: _late_models.LateGeneration,
) -> _ChildScan:
    """Read the consumers a held ref has to be proved against, if any."""
    if not _late_cleanup_reading._held_snapshots(generation):
        return _ChildScan([], {}, {})
    return _late_cleanup_reading._consumer_scan(gh, issue, generation)
