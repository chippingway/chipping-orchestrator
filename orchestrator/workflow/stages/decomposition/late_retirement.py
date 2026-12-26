# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Retire a superseded candidate onto its children and reclaim its recorded branch.

The umbrella label and then the retired generation are written before any
child runs.
Activation preserves the shared walk's owner and publication barriers; cleanup
runs afterwards and records failures for the umbrella's terminal to retry.
The transaction calls these effects only after its fresh supersession checks.
The requirements baseline the umbrella's drift check reads is not taken here.
The order, and why the handoff reads the thread no further, are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared
split actually does").
"""
from __future__ import annotations

import logging

from orchestrator.workflow.late_split import (
    events as _events,
    telemetry as _telemetry,
)
from orchestrator.workflow.late_split.models import LateFailure, LateGeneration
from orchestrator.workflow.late_split.obligations import (
    LateObligations,
    LateResource,
    LateResourceKind,
    LateResourceState,
)
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.stages.decomposition import (
    activation as _activation,
    late_branch_reclamation as _late_branch_reclamation,
    late_cleanup_reading as _late_cleanup_reading,
    late_cleanup_state as _late_cleanup_state,
    late_outcome as _late_outcome,
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    parents as _parents,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition
from orchestrator.workflow.stages.decomposition.models import _SplitPlan
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


_DECOMPOSING_STAGE = "decomposing"


_PR_NUMBER = "pr_number"


def _handed_to_children(
    context: _LateContext, plan: _SplitPlan, branch: str,
) -> _LateDisposition | None:
    """Retire the generation onto `umbrella`, then let the children run.

    The label goes first and the retirement write after it, both before any
    child runs; what a crash between the two costs is in the docs the module
    links. The branch the issue still owes the remote is recorded in the
    retirement write, so the obligation is durable before the cleanup that
    reconciles it is attempted -- and the activation that follows can
    therefore never be waiting on it.

    Reports the disposition that stopped short of activation, or what
    `_activated` answers. The owner read behind the retirement write
    (`late_owner._still_activating`) is the last full one and catches a close
    that landed during that write; past it only the close latch is asked.

    Activation is last and is best-effort: a child this pass could not flip,
    or every child where their labels could not be read, is left to the
    umbrella's next dependency poll, which checks each child's eligibility
    again and releases those whose dependencies are done. None therefore
    does not mean a child started.
    """
    context.generation = _settled_generation(context.generation, branch)
    # The pull request this issue recorded is closed and carries superseded
    # work. Left in place it would point every later reader -- and the merged-PR
    # terminal above all -- at a change the umbrella's children are replacing.
    context.state.set(_PR_NUMBER, None)
    context.gh.set_workflow_label(context.issue, WorkflowLabel.UMBRELLA)
    _late_park_state._persist(context)
    ended = _late_owner._still_activating(context)
    if ended is not None:
        return ended
    return _activated(context, plan)


def _activated(
    context: _LateContext, plan: _SplitPlan,
) -> _LateDisposition | None:
    """Let the children this split may still start, run.

    The walk asks the latch before every relabel of its own, and what it does
    with a close it finds there is HOLD the children after it -- it does not
    own this issue's record. So the answer is asked for again here, and the
    cycle ends on it: a transaction that reported settled would go on to
    reclaim the superseded branch, which is external work on an issue this
    reading says nobody wants, and would leave no mark saying why.
    """
    scan = _parents._read_child_labels(
        context.gh, context.issue, [number for number, _ in plan.created],
    )
    if scan is None:
        log.warning(
            "issue=#%d could not read its children to activate them; the "
            "umbrella's own walk retries on its next dependency poll",
            context.issue.number,
        )
        return None
    _activation._activate_ready_children(
        context.gh, context.spec, context.issue, context.state, scan,
    )
    return _late_owner._latch_stops(context)


def _reclaimed_branch(context: _LateContext, branch: str) -> None:
    """Take the first swing at the superseded branch, and record the answer.
    """
    context.generation = _late_branch_reclamation._reclaim_branch(
        context.gh,
        context.spec,
        context.issue.number,
        context.generation,
        branch,
    )
    deleted = branch not in _late_cleanup_reading._owed_branches(context.generation)
    if not deleted:
        _late_outcome._emit_failure(context, LateFailure.BRANCH_CLEANUP_FAILED)
    _late_park_state._persist(context)
    _emit_cleanup(context, branch, deleted)


def _settled_generation(
    generation: LateGeneration, branch: str,
) -> LateGeneration:
    """What is left of a generation whose candidate became children.

    The measurement goes; the identity, both commits, both ledgers (this
    branch newly owed), the child register, and the publication group stay.
    """
    owed = _late_cleanup_state._record_branch_obligation(generation, branch)
    return LateGeneration(
        cycle_id=owed.cycle_id,
        generation=owed.generation,
        root_issue=owed.root_issue,
        current_issue=owed.current_issue,
        lineage_depth=owed.lineage_depth,
        scope=owed.scope,
        candidate_sha=owed.candidate_sha,
        base_sha=owed.base_sha,
        phase=LatePhase.CLEANING_UP,
        publication=owed.publication,
        obligations=LateObligations(
            resources=owed.obligations.resources,
            consumers=owed.obligations.consumers,
        ),
        split_children=owed.split_children,
        links_announced=owed.links_announced,
    )


def _emit_cleanup(
    context: _LateContext, branch: str, deleted: bool,
) -> None:
    """Report what happened to the superseded branch, on both sinks."""
    _telemetry.emit_late_event(
        context.gh,
        _events.LateEvent(
            family=_events.LateEventFamily.CLEANUP,
            resource=LateResource(
                kind=LateResourceKind.BRANCH,
                target=branch,
                resource_state=(
                    LateResourceState.RECONCILED if deleted
                    else LateResourceState.FAILED
                ),
            ),
        ),
        context.generation,
        stage=_DECOMPOSING_STAGE,
    )
