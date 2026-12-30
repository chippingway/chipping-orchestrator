# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Checkout removal after re-reading the identity and the exact commit the verdict cleared.

Where this step stands in the teardown is in
`docs/configuration.md#cadence-and-budgets` ("What it deletes, and in what
order").
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.git.worktrees import (
    candidates as _candidates,
    evidence,
    maintenance_results as _maintenance_results,
    models as _models,
    reclaim,
    tip_evidence as _tip_evidence,
)


def _checkout_stop(
    artifacts: _candidates.IssueArtifacts, worktree: Path, proven: str | None,
) -> _maintenance_results.MaintenanceReason | None:
    """Whether the checkout is still the issue's own, on the commit that was cleared.

    The identity is read again because a checkout switched onto another branch
    can carry the same commit and is no longer the issue's checkout, so it is
    answered as an artifact that moved. The commit is read because of what the
    removal takes with it (`tip_evidence._checkout_tip`).

    A checkout with no proof is refused rather than removed. An eligible
    verdict carries one, so reaching this means the two halves disagree.
    """
    identity = evidence._checkout_identity(artifacts.spec, artifacts.issue_number, worktree)
    if identity is _models.ProbeAnswer.REFUTED:
        return _maintenance_results.MaintenanceReason.TIP_MOVED
    if identity is not _models.ProbeAnswer.CONFIRMED:
        return _maintenance_results.MaintenanceReason.TIP_UNREADABLE
    tip = _tip_evidence._checkout_tip(worktree)
    if proven is None or tip.answer is not _models.ProbeAnswer.CONFIRMED:
        return _maintenance_results.MaintenanceReason.TIP_UNREADABLE
    if tip.sha != proven:
        return _maintenance_results.MaintenanceReason.TIP_MOVED
    return None


def _take_checkouts(
    candidate: _candidates.MaintenanceCandidate, cleared: dict[str, str],
) -> _maintenance_results.MaintenanceResult | None:
    """Take every checkout of this candidate down, or say where its teardown stops.

    None is the step being done -- every tree removed, or none reported in the
    first place -- and a result is the teardown ending on one of them.
    """
    for worktree in candidate.artifacts.worktrees:
        stopped = _take_checkout(candidate, worktree, cleared)
        if stopped is not None:
            return stopped
    return None


def _take_checkout(
    candidate: _candidates.MaintenanceCandidate,
    worktree: Path,
    cleared: dict[str, str],
) -> _maintenance_results.MaintenanceResult | None:
    """Take one checkout down, or say why the teardown stops on it."""
    stopped = _checkout_stop(candidate.artifacts, worktree, cleared.get(str(worktree)))
    if stopped is not None:
        return _maintenance_results._answered(candidate, stopped, str(worktree))
    removed = reclaim._remove_recognized_worktree(
        candidate.artifacts.spec, worktree,
    )
    if removed:
        return None
    return _maintenance_results._answered(
        candidate, _maintenance_results.MaintenanceReason.WORKTREE_REMOVAL_FAILED, str(worktree),
    )
