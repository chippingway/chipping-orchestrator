# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Admission to late adjudication: recover owed effects, prove evidence, then hold the PR.

These gates run before a recorded answer is reused or a new run is bought.
The live-generation predicate leaves ordinary decomposition to its own budget
gate. Eligible generations reach `late_evidence` before the pull-request hold,
so no hold or spawn runs over a record or frozen pair this host cannot prove.
Where these gates sit in the stage is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.workflow.late_split.models import LateFailure, LateGeneration
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.stages.decomposition import (
    late_evidence as _late_evidence,
    late_hold as _late_hold,
    late_outcome as _late_outcome,
    late_owner as _late_owner,
    late_park_delivery as _late_park_delivery,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    late_retry_cap as _late_retry_cap,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition

_HOLD_FAILED_PARK = (
    "could not put the adjudication hold on the pull request this issue's "
    "candidate stands on, so no late decomposer was spawned and the committed "
    "candidate stays unpublished. Settle the pull request, then the next tick "
    "retries the same reconciliation against the same frozen commit."
)


def _blocked_before_running(
    context: _LateContext,
) -> _LateDisposition | None:
    """What stops this tick before any agent could run, if anything does.

    The owed owner read and a stranded park notice are asked ahead of the
    live-generation gate, for the reasons
    `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The owner
    read a finished run has to pass") gives. The read comes first -- an owner that
    turns out to be closed cancels the cycle, and a cancelled cycle's parks
    explain a candidate nobody is adjudicating any more.

    Everything below the live-generation gate is one short circuit, because
    every one of them parks on its own and every one of them stops the tick.
    Ahead of all of them, the branch the candidate stands on is resolved:
    every verdict is settled on it -- an acceptance pushes to it, a split
    supersedes the pull request on it and reclaims it -- so a record naming no
    branch live work may use raises `naming.BranchRefused` before a park is
    taken, the host is probed, or the pull request is held. The checkout the
    adjudicator reads the candidate in, where one stands, is held to the same
    branch (`creation._retained_checkout`): a tree there that is not proven
    the issue's own refuses the adjudication the same way, and a missing one
    is the missing-worktree park the spawn takes.
    """
    _late_park_delivery._reconcile_notice_delivery(context)
    owed = _late_owner._reconcile_pending_owner_check(context)
    if owed is not None:
        return owed
    _late_park_delivery._redeliver_park_notice(context)
    if not _is_adjudicable(context.generation):
        return _LateDisposition.NOT_LATE
    _naming._resolve_branch_name(context.state, context.spec, context.issue.number)
    _worktree_creation._retained_checkout(context.spec, context.issue.number)
    if _parks_before_running(context):
        return _LateDisposition.PARKED
    return None


def _parks_before_running(context: _LateContext) -> bool:
    """Whether something hands this issue back before an agent could run.

    Ordered, and each step is only reached because the one above it passed:
    the spent spawn budget, the record, the two commits on this host, and
    only then the hold -- the one step of the four that changes the pull
    request itself.
    """
    return (
        _late_retry_cap._park_owns_the_tick(context)
        or not _late_evidence._has_frozen_evidence(context)
        or not _late_evidence._holds_the_objects(context)
        or not _hold_pull_request(context)
    )


def _hold_pull_request(context: _LateContext) -> bool:
    """Reconcile the cycle-marked hold, or park without spawning."""
    context.generation = context.generation.at_phase(
        LatePhase.HOLDING_PLAN_PR,
    )
    hold = _late_hold._reconcile_hold(
        context.gh, context.issue, context.state, context.generation,
    )
    context.generation = hold.generation
    context.displaced_hold = hold.displaced
    if not hold.failed:
        return True
    _late_outcome._emit_failure(context, LateFailure.PLAN_PR_HOLD_FAILED)
    _late_parks._park(
        context, _HOLD_FAILED_PARK, reason=_late_park_state.PARK_HOLD_FAILED,
    )
    return False


def _is_adjudicable(generation: LateGeneration) -> bool:
    """Whether this issue carries a live oversized generation to adjudicate.

    An absent generation, never recorded or already retired, has nothing to
    adjudicate, a measured candidate at or below its ceiling publishes
    unadjudicated, and a cancelled cycle is cleanup-only -- none of the three
    may spawn.
    """
    return (
        generation.is_present
        and generation.is_oversized
        and not generation.cancelled
    )
