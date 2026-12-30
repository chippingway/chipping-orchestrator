# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The outcome, reason, and retained evidence from acting on a maintenance candidate.

What each value means is in
`docs/observability.md#analytics-sink-analytics_log_path`
("terminal_artifact_cleanup records").
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from orchestrator.git.worktrees import (
    candidates as _candidates,
    models as _models,
)
from orchestrator.git.worktrees.models import Retention


class MaintenanceOutcome(StrEnum):
    """What one maintenance pass over one candidate did.

    `RETAINED` and `FAILED` stay apart: collapsed together, an operator could
    not tell a host that is behaving from one that is not.
    """

    CLEANED = "cleaned"
    RETAINED = "retained"
    FAILED = "failed"


class MaintenanceReason(StrEnum):
    """Why one maintenance pass ended where it did.

    `UNPROVEN` is one member rather than a copy of `RetentionReason` because the
    result carries those retentions themselves. `WRITER_CLAIM_REFUSED` stays
    apart from `ACTIVE_CLAIM` because it can be a claim namespace an operator
    has to repair.
    """

    RECLAIMED = "reclaimed"
    UNPROVEN = "unproven"
    RECENT_ACTIVITY = "recent_activity"
    ACTIVITY_UNREADABLE = "activity_unreadable"
    ACTIVE_CLAIM = "active_claim"
    CLAIM_UNREADABLE = "claim_unreadable"
    WRITER_CLAIM_REFUSED = "writer_claim_refused"
    TIP_MOVED = "tip_moved"
    TIP_UNREADABLE = "tip_unreadable"
    BRANCH_CHECKED_OUT = "branch_checked_out"
    WORKTREE_REMOVAL_FAILED = "worktree_removal_failed"
    REMOTE_DELETE_FAILED = "remote_delete_failed"
    LOCAL_DELETE_FAILED = "local_delete_failed"


@dataclass(frozen=True)
class MaintenanceResult:
    """What one pass over one candidate decided, and what it is about.

    One record per candidate rather than one per artifact, because the first
    refusal ends the whole candidate.

    `subject` names what the reason is about, spelled the way a retention's is,
    and is empty for a reclaimed candidate. `retentions` is the
    classification's own answer, carried only where that kept the candidate.
    """

    candidate: _candidates.MaintenanceCandidate
    outcome: MaintenanceOutcome
    reason: MaintenanceReason
    subject: str = ""
    retentions: tuple[Retention, ...] = ()


_OUTCOMES = MappingProxyType({
    MaintenanceReason.RECLAIMED: MaintenanceOutcome.CLEANED,
    MaintenanceReason.UNPROVEN: MaintenanceOutcome.RETAINED,
    MaintenanceReason.RECENT_ACTIVITY: MaintenanceOutcome.RETAINED,
    MaintenanceReason.ACTIVITY_UNREADABLE: MaintenanceOutcome.RETAINED,
    MaintenanceReason.ACTIVE_CLAIM: MaintenanceOutcome.RETAINED,
    MaintenanceReason.CLAIM_UNREADABLE: MaintenanceOutcome.RETAINED,
    MaintenanceReason.WRITER_CLAIM_REFUSED: MaintenanceOutcome.RETAINED,
    MaintenanceReason.TIP_MOVED: MaintenanceOutcome.RETAINED,
    MaintenanceReason.TIP_UNREADABLE: MaintenanceOutcome.RETAINED,
    MaintenanceReason.BRANCH_CHECKED_OUT: MaintenanceOutcome.RETAINED,
    MaintenanceReason.WORKTREE_REMOVAL_FAILED: MaintenanceOutcome.FAILED,
    MaintenanceReason.REMOTE_DELETE_FAILED: MaintenanceOutcome.FAILED,
    MaintenanceReason.LOCAL_DELETE_FAILED: MaintenanceOutcome.FAILED,
})


def _answered(
    candidate: _candidates.MaintenanceCandidate,
    reason: MaintenanceReason,
    subject: str = "",
    retentions: tuple[_models.Retention, ...] = (),
) -> MaintenanceResult:
    """One candidate's answer, with the outcome its reason fixes."""
    return MaintenanceResult(
        candidate=candidate,
        outcome=_OUTCOMES[reason],
        reason=reason,
        subject=subject,
        retentions=retentions,
    )
