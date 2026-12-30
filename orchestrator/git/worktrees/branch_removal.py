# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Remote and local branch removal at the commits a verdict proved.

A complete checkout listing gates branch deletion; each delete names the proved
tip, and any refusal stops the remaining candidate actions, since the
host or the remote may then not be as the verdict read it. Which side goes first,
and why, is in
`docs/configuration.md#cadence-and-budgets` ("What it deletes, and in what
order").
"""
from __future__ import annotations

from orchestrator.git.worktrees import (
    candidates as _candidates,
    checkout_listing as _checkout_listing,
    maintenance_results as _maintenance_results,
    models as _models,
    reclaim,
    tip_evidence as _tip_evidence,
)


def _take_remote_branch(
    candidate: _candidates.MaintenanceCandidate, branch: str, proven: str,
) -> _maintenance_results.MaintenanceResult | None:
    """Take one branch off the remote, or say why the teardown stops here.

    A branch that is not there is a step already done. One that moves past
    this reading is refused by the leased delete (`reclaim._delete_remote_branch_at`).
    """
    spec = candidate.artifacts.spec
    published = _tip_evidence._published_tip(spec, branch)
    if published.answer is _models.ProbeAnswer.UNREADABLE:
        return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.TIP_UNREADABLE, branch)
    if published.answer is _models.ProbeAnswer.REFUTED:
        return None
    if published.sha != proven:
        return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.TIP_MOVED, branch)
    if reclaim._delete_remote_branch_at(spec, branch, proven):
        return None
    return _maintenance_results._answered(
        candidate, _maintenance_results.MaintenanceReason.REMOTE_DELETE_FAILED, branch,
    )


def _take_local_branch(
    candidate: _candidates.MaintenanceCandidate, branch: str, proven: str,
) -> _maintenance_results.MaintenanceResult | None:
    """Take one branch out of the clone, or say why the teardown stops here.

    A branch the clone no longer has is a step already done. One that moves
    past this reading is refused by the pinned delete.
    """
    spec = candidate.artifacts.spec
    tip = _tip_evidence._local_branch_tip(spec, branch)
    if tip.answer is _models.ProbeAnswer.REFUTED:
        return None
    if tip.answer is _models.ProbeAnswer.UNREADABLE:
        return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.TIP_UNREADABLE, branch)
    if tip.sha != proven:
        return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.TIP_MOVED, branch)
    if reclaim._delete_local_ref_at(spec, branch, proven):
        return None
    return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.LOCAL_DELETE_FAILED, branch)


def _take_branches(
    candidate: _candidates.MaintenanceCandidate, cleared: dict[str, str],
) -> _maintenance_results.MaintenanceResult | None:
    """Take every cleared branch of this candidate, in the order it was named.

    A branch nothing cleared ENDS the candidate rather than being passed over:
    a name that is gone at one reading can be back at the next, pushed by a run
    this pass never saw.

    Which branches some tree of this clone is still standing on is read once
    here, after every checkout of this candidate has come down and before any
    branch goes (`checkout_listing._checked_out_branches` has why it is asked).
    """
    standing = _checkout_listing._checked_out_branches(candidate.artifacts.spec)
    for branch in candidate.artifacts.branches:
        stopped = _take_branch(candidate, branch, cleared, standing)
        if stopped is not None:
            return stopped
    return None


def _take_branch(
    candidate: _candidates.MaintenanceCandidate,
    branch: str,
    cleared: dict[str, str],
    standing: frozenset[str] | None,
) -> _maintenance_results.MaintenanceResult | None:
    """Take one branch off both hosts, or say why the teardown stops on it.

    A listing that could not be taken keeps the branch.
    """
    proven = cleared.get(branch)
    if proven is None:
        return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.TIP_UNREADABLE, branch)
    if standing is None:
        return _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.TIP_UNREADABLE, branch)
    if branch in standing:
        return _maintenance_results._answered(
            candidate, _maintenance_results.MaintenanceReason.BRANCH_CHECKED_OUT, branch,
        )
    return (
        _take_remote_branch(candidate, branch, proven)
        or _take_local_branch(candidate, branch, proven)
    )
