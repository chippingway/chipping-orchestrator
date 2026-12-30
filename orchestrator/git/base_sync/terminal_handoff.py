# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""End an interrupted auto-rebase attempt whose pull request is over.

One write ends the whole handoff: the attempt, the debt the gate recorded for a
push no terminal pull request can receive, and the permission beside it. When
that permission is settled, dropped, or left standing is in
`docs/state-machine.md#pinned-state` ("Exemption identity and rotation").
"""
from __future__ import annotations

from orchestrator.git.base_sync import attempts, checkpoints
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoveryContext,
)


def _retires_the_terminal_handoff(
    context: _AutoRebaseContext | _AutoRebaseRecoveryContext,
    published: str,
) -> bool:
    """Settle or drop what an attempt owed a pull request that is over; whether the write ending it landed.

    Cleared one at a time, the records that stay are what stop the issue
    finishing: the reconciliation ahead of every handler reads a standing debt
    as a commit the pull request never received, cannot enter a publication
    that is over, and parks -- so the stage that would finalize the merge never
    runs. So the approval is cleared whatever commit it names and whatever it is
    leased to, without asking whether this attempt recorded it.

    Nothing is written, and nothing reported, until the comment, read afresh,
    still spells the attempt and its evidence as the tick last confirmed them.
    The record a settled transfer owes the sinks is then made only behind the
    write that landed it, and one an earlier tick settled and never reported is
    made first. A write that did not land leaves its proof, where the comment
    carries it, for the dispatcher's reconciliation to report (`late_reconcile`).
    """
    from orchestrator.workflow.stages.implementing import (
        late_approval_state as _late_approval_state,
        late_records as _records,
        late_transfer_telemetry as _transfer_telemetry,
    )
    if not checkpoints._still_owns_the_attempt(
        context.gh, context.issue, context.state, "ending the handoff of a pull request that is over",
    ):
        return False
    gate = _records._gate(
        context.gh, context.spec, context.issue, context.state,
        context.worktree,
    )
    _transfer_telemetry._reports_a_settled_transfer(gate)
    rotation = _settles_or_drops(
        gate, published, str(context.pending_pre_rebase_sha or ""),
        context.pr_number,
    )
    _late_approval_state._forget_approval(context.state)
    attempts._clears_the_attempt(context.state)
    if not checkpoints._lands_the_checkpoint(context.gh, context.issue, context.state, "ending the handoff"):
        return False
    _transfer_telemetry._reports_the_transfer(gate, rotation)
    return True


def _settles_or_drops(gate, published: str, anchor: str, pr_number: int):
    """Stage what the permission beside a terminal attempt becomes.

    Settled where the pull request ended, merged or closed, on the rewrite this
    attempt's permission names, with the receipt that says so leased to the anchor
    its push was made from: dropped, the verdict would stay on the commit the rewrite
    replaced and the one it ended on would be covered by nothing. Otherwise dropped
    where the rollback would drop it, and left standing everywhere else.
    """
    from orchestrator.workflow.stages.implementing import (
        late_publication_state as _late_publication_state,
        late_rotation as _rotation,
        late_transfer as _transfer,
    )
    rotation = _rotation._settles_a_merged_transfer(
        gate, published, anchor, pr_number,
    )
    if rotation.staged:
        _late_publication_state._record_publication(
            gate.state, published, anchor, pr_number,
        )
    else:
        _transfer._abandoned_authorization(gate, anchor)
    return rotation
