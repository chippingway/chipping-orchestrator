# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the adjudication before this one already did outside this process.

Asked once, ahead of the notice and ahead of the spawn. Children and a
snapshot obligation in any state put a candidate past the point of
replacement, and both are read off the record rather than guessed.

Why each does, and what the hand-back leaves standing, are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a human can
still change once the transaction has started").

The hand-back is the reconciliation owner's own park rather than one written
here. A refusal is a late exit like every other: it stages the same reason,
completes on the same record, and rides out past the same fresh owner read --
so the issue learns about it on exactly the terms a reconciliation that failed
would have used.
"""
from __future__ import annotations

from orchestrator.workflow.late_split.obligations import LateResourceKind
from orchestrator.workflow.stages.decomposition import (
    late_park_state as _late_park_state,
    late_revision_reconciliation as _late_reconciliation,
)
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSettlement
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

_STRANDED_CHILDREN_PARK = (
    "this issue's committed candidate cannot be revised: the adjudication "
    "before this one already created {children} from it, and a new candidate "
    "would be split into a manifest that has nothing to do with them. The "
    "children, the recorded verdict, and your comment all stand. Decide what "
    "the existing children should be first -- close them and clear this "
    "issue's `late_split_children`, or let them run -- and the next tick "
    "continues from there."
)

_STRANDED_SNAPSHOT_PARK = (
    "this issue's committed candidate cannot be revised: the adjudication "
    "before this one has already asked the remote to preserve it, and this "
    "issue records that obligation. A new candidate would replace the commit "
    "the reclamation names, leaving the ref it created behind for good -- "
    "nothing would then be able to prove the ref is ours to delete. The "
    "recorded verdict and your comment both stand. Let the split finish, or "
    "settle the snapshot obligation on this issue by hand, and the next tick "
    "continues from there."
)


def _stranded_by_effects(
    context: _LateContext, agent_result=None,
) -> _LateContentSettlement | None:
    """Refuse to replace a candidate whose split has already acted outside.

    `None` is the answer for a candidate still free to be replaced, which is
    what lets the revision carry on. The children are asked about first
    because they are the effect a human can see and the park can name them;
    the snapshot obligation is the one only the record knows about, and it
    stands on its own wherever no child was ever created from it.

    `agent_result` is the run a captured revision's recovery asks this again
    for, whose capture is withdrawn right behind the park's own write; None
    ahead of a launch, where nothing has run.
    """
    if context.generation.split_children:
        return _late_reconciliation._parked(
            context, _STRANDED_CHILDREN_PARK.format(
                children=", ".join(
                    f"#{number}"
                    for number in context.generation.split_children
                ),
            ),
            reason=_late_park_state.PARK_REVISION_UNANSWERED,
            agent_result=agent_result,
        )
    if not _owes_a_snapshot(context.generation):
        return None
    return _late_reconciliation._parked(
        context,
        _STRANDED_SNAPSHOT_PARK,
        reason=_late_park_state.PARK_REVISION_UNANSWERED,
        agent_result=agent_result,
    )


def _owes_a_snapshot(generation) -> bool:
    """Whether this issue records a snapshot the remote may already hold.

    An opaque ledger answers yes.
    """
    if generation.obligations.is_opaque:
        return True
    return any(
        entry.kind == LateResourceKind.SNAPSHOT_REF
        for entry in generation.obligations.resources
    )
