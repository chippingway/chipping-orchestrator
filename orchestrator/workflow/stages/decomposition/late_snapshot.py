# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The immutable copy every child of a split is cut from, taken before any.

Three steps in order: the intent on the obligation ledger, the
create-or-verify, and the proof by fetch, with the ledger written again once
the proof holds. Each ledger write is attempted rather than proved
(`_recorded`). Why, and what each refuses, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication`
("What a cleared split actually does").

All of it runs against `target_root` rather than the candidate's worktree.
The object being preserved is in the store the linked worktrees share, so the
push has it either way -- and the clone is the operator-owned one, which is
where the verifying fetch has to land anyway and is there whether or not this
host still has the developer's checkout.

Each refusal handled here -- a ref that cannot be named, an obligation an
opaque ledger cannot record, a create or a proof that did not establish the
frozen commit -- parks the issue and emits a typed `snapshot_failed` wherever
telemetry accepts the generation as a late record; a `RecordRefused` from the
pinned writer propagates instead. What each leaves on the ledger, and the
retry, are in the section linked above.
"""
from __future__ import annotations

import logging
from dataclasses import replace
from types import MappingProxyType

from orchestrator.git.snapshots import namespace as _namespace, refs as _snapshot_refs
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split import events as _events, telemetry as _telemetry
from orchestrator.workflow.late_split.models import LateFailure
from orchestrator.workflow.late_split.obligations import LateResource, LateResourceKind, LateResourceState
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.stages.decomposition import (
    late_outcome as _late_outcome,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

log = logging.getLogger("orchestrator.workflow")

_DECOMPOSING_STAGE = "decomposing"

# The two answers that mean the candidate is preserved. They are kept apart by
# the transport so an operator can tell a write from a read, and folded here
# because what the transaction does next is identical.
_ESTABLISHED = frozenset((
    _snapshot_refs.SnapshotOutcome.CREATED,
    _snapshot_refs.SnapshotOutcome.PRESENT,
))

_SNAPSHOT_FAILED_PARK = (
    "the committed candidate for this issue was adjudicated as a split, but "
    "the immutable snapshot its children would be cut from could not be "
    "established ({reason}). No child issue was created, nothing was "
    "superseded, and the recorded verdict still stands -- the next tick "
    "retries the same snapshot against the same frozen commit without "
    "re-running any agent."
)

_UNRECORDABLE_REASON = (
    "this issue's obligation ledger holds an entry this orchestrator cannot "
    "read, so the snapshot could not be recorded on it"
)

_MISMATCH_REASON = (
    "the snapshot ref already exists at a different commit and is never "
    "overwritten"
)

_UNREADABLE_REASON = "the remote could not be asked what the ref is at"

_REFUSED_REASON = "the remote refused the ref, or would not serve it back"

# What each transport answer means to a human reading the park. The two
# successes are not here: they never reach the sentence.
_REASONS = MappingProxyType({
    _snapshot_refs.SnapshotOutcome.MISMATCH: _MISMATCH_REASON,
    _snapshot_refs.SnapshotOutcome.UNREADABLE: _UNREADABLE_REASON,
    _snapshot_refs.SnapshotOutcome.REFUSED: _REFUSED_REASON,
})


def _snapshot_for_split(context: _LateContext) -> str | None:
    """Preserve this generation's candidate, and name the ref that holds it.

    Answers the ref on success and None on every refusal this module
    handles, having already parked the issue -- so a caller reads one value
    and creates nothing when it is absent.
    """
    ref = _intended_ref(context)
    if ref is None:
        return None
    if not _recorded(context, ref, LateResourceState.PENDING):
        return None
    outcome = _snapshot_refs.create_snapshot_ref(
        context.spec,
        context.spec.target_root,
        ref=ref,
        sha=context.generation.candidate_sha,
    )
    if outcome not in _ESTABLISHED:
        return _refused(context, ref, outcome)
    proven = _snapshot_refs.prove_snapshot_ref(
        context.spec,
        context.spec.target_root,
        ref=ref,
        sha=context.generation.candidate_sha,
    )
    if proven != _snapshot_refs.SnapshotOutcome.PROVEN:
        return _refused(context, ref, proven)
    return ref if _retained(context, ref) else None


def _intended_ref(context: _LateContext) -> str | None:
    """The ref this generation's snapshot is written under, or a park.

    Built from the identities rather than from anything a human wrote, and
    refused rather than approximated: the fields it is assembled from come out
    of a pinned comment, so a damaged one would otherwise become a ref this
    orchestrator pushed and could not recognize again.
    """
    generation = context.generation
    try:
        return _namespace.snapshot_ref(
            issue_number=generation.current_issue,
            cycle_id=generation.cycle_id,
            generation=generation.generation,
        )
    except _namespace.InvalidSnapshotRef as refused:
        _parked(context, str(refused))
        return None


def _recorded(
    context: _LateContext, ref: str, resource_state: LateResourceState,
) -> bool:
    """Write what this generation owes the remote for the snapshot.

    Attempted ahead of the push for `pending` and after the proof for
    `retained`, so a write that lands never leaves the ledger behind the
    remote: an obligation recorded for a ref that was never created costs a
    reclamation one read, while a ref created with no obligation recorded is
    an object nothing on the issue can name. The pinned writer's answer is not
    checked: a write it declines without raising still answers True, and a
    `RecordRefused` it raises propagates.

    Refused outright, with a park, when the ledger is opaque.
    """
    try:
        updated = replace(
            context.generation, obligations=context.generation.obligations.with_resource(LateResource(
                kind=LateResourceKind.SNAPSHOT_REF,
                target=ref,
                resource_state=resource_state,
            )),
        )
    except _formats.InvalidLateValue:
        log.error(
            "issue=#%d cannot record the snapshot obligation: %s",
            context.issue.number, _UNRECORDABLE_REASON,
        )
        _parked(context, _UNRECORDABLE_REASON)
        return False
    context.generation = replace(
        updated, phase=LatePhase.SNAPSHOTTING,
    )
    _late_park_state._persist(context)
    return True


def _retained(context: _LateContext, ref: str) -> bool:
    """Record the proved snapshot as one the remote is deliberately holding.

    `retained` rather than `reconciled`, because the obligation is not over:
    the entry has to say the difference between one being held on purpose and
    one whose reclamation was refused. When a retained snapshot may go is
    `late_cleanup_proof`'s.
    """
    if not _recorded(context, ref, LateResourceState.RETAINED):
        return False
    _emit(context, ref, LateResourceState.RETAINED)
    log.info(
        "issue=#%d preserved candidate %s under %s before creating any child",
        context.issue.number, context.generation.candidate_sha, ref,
    )
    return True


def _refused(
    context: _LateContext,
    ref: str,
    outcome: _snapshot_refs.SnapshotOutcome,
) -> None:
    """Record and announce a snapshot that could not be established.

    The ledger entry is left behind on purpose. A `failed` obligation is still
    an obligation -- the create may have landed and the verification may be
    what failed -- so a reclamation has a ref to ask about rather than a gap.
    """
    _recorded(context, ref, LateResourceState.FAILED)
    _emit(context, ref, LateResourceState.FAILED)
    _parked(context, _REASONS.get(outcome, _REFUSED_REASON))


def _emit(
    context: _LateContext, ref: str, resource_state: LateResourceState,
) -> None:
    """Report what happened to this one external resource, on both sinks."""
    _telemetry.emit_late_event(
        context.gh,
        _events.LateEvent(
            family=_events.LateEventFamily.SNAPSHOT,
            resource=LateResource(
                kind=LateResourceKind.SNAPSHOT_REF,
                target=ref,
                resource_state=resource_state,
            ),
        ),
        context.generation,
        stage=_DECOMPOSING_STAGE,
    )


def _parked(context: _LateContext, reason: str) -> None:
    """Hand the issue back, saying which part of the snapshot did not hold."""
    _late_outcome._emit_failure(context, LateFailure.SNAPSHOT_FAILED)
    _late_parks._park(
        context,
        _SNAPSHOT_FAILED_PARK.format(reason=reason),
        reason=_late_park_state.PARK_SNAPSHOT_FAILED,
    )
