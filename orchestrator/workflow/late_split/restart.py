# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two-phase restart marker, and the identities it is allowed to name.

A restart after a completed cancellation is a transaction over the same pinned
comment: the new cycle is persisted first, the notice and the label follow,
and only a reconciled pair retires the marker. This owner is both halves of
that, kept apart from the round trip beside it because what it decides is an
identity, not a field: which cycle a restart intends, and whether the one a
crashed tick left behind may still be believed.

What makes a marker believable, why retiring refuses while an obligation is
owed, and what the fresh cycle keeps are in
`docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

import dataclasses
from enum import StrEnum
from typing import Any

from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import identity as _identity
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.late_split.obligations import LateResourceState
from orchestrator.workflow.state import WorkflowLabel


class LateRestartTarget(StrEnum):
    """The two states a restart may put an issue back into.

    The current `DECOMPOSE` setting chooses between them; nothing else is a
    restart, so nothing else is recordable or applicable as one.
    """

    DECOMPOSING = WorkflowLabel.DECOMPOSING
    IMPLEMENTING = WorkflowLabel.IMPLEMENTING


def restart_target(given: Any) -> LateRestartTarget | None:
    """Return the label a restart may apply, or None for anything else."""
    try:
        return LateRestartTarget(given)
    except (TypeError, ValueError):
        return None


def obligations_settled(generation: LateGeneration) -> bool:
    """Whether every external obligation this generation recorded is discharged.

    A ledger this binary could not fully read counts as unsettled, because
    what it could not type it also cannot see the state of. Past being
    readable, the consumer ledger is not asked about: it is what retains a
    snapshot rather than an obligation of its own, and a snapshot still being
    retained is a resource entry that has not reconciled.
    """
    if generation.obligations.is_opaque:
        return False
    return all(
        entry.resource_state is LateResourceState.RECONCILED
        for entry in generation.obligations.resources
    )


def begin_restart(
    generation: LateGeneration,
    *,
    target: str,
) -> LateGeneration:
    """Return the record that stands while a restart is half-applied.

    The target is checked first and always, even over a standing marker.

    Then create-or-keep: a marker this domain could have written already IS
    this restart, so re-entering after a crash resumes it rather than minting
    a second one and posting a second notice. One that could not be is
    re-minted from the current cycle.
    """
    wanted = restart_target(target)
    if wanted is None:
        raise _formats.InvalidLateValue(
            f"restart_target is not recordable ({type(target).__name__})",
        )
    if _is_believable(generation):
        return generation
    return dataclasses.replace(
        generation,
        restart_pending=True,
        restart_target=str(wanted),
        restart_cycle_id=_identity.next_identity(generation.cycle_id),
        restart_predecessor=generation.cycle_id,
    )


def retire_restart(generation: LateGeneration) -> LateGeneration:
    """Return the fresh cycle a fully reconciled restart leaves behind.

    Only the identities that keep the new cycle joinable to the old one
    survive -- the cycle it is, the issue and root it belongs to, and the
    cycle it succeeds, with the lineage depth back at the root's 0.

    Raises `InvalidLateValue` while any obligation is still owed.

    Which cycle it becomes is the marker's only while the whole marker is
    believable; otherwise it and its predecessor come from the cycle in hand.
    """
    if not obligations_settled(generation):
        raise _formats.InvalidLateValue(
            "restart cannot retire while an external obligation is owed",
        )
    if _is_believable(generation):
        minted = generation.restart_cycle_id
        predecessor = generation.restart_predecessor
    else:
        minted = _identity.next_identity(generation.cycle_id)
        predecessor = generation.cycle_id
    return LateGeneration(
        cycle_id=minted,
        root_issue=generation.root_issue,
        current_issue=generation.current_issue,
        lineage_depth=0,
        restart_predecessor=predecessor or None,
    )


def _is_believable(generation: LateGeneration) -> bool:
    """Whether the whole pending marker is one this domain could have written."""
    if not generation.restart_pending:
        return False
    if restart_target(generation.restart_target) is None:
        return False
    if not _pinned_values.whole_number(generation.restart_predecessor):
        return False
    if generation.restart_predecessor != generation.cycle_id:
        return False
    return generation.restart_cycle_id == _identity.next_identity(
        generation.cycle_id,
    )
