# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Order and prove snapshot reclamation before deleting its exact remote ref.

The ref is marked `reclaiming` before a fresh consumer proof and deletion,
unless its entry already reads `reclaiming` or `failed` (`_ordered`); proof and
deletion are taken under every recorded consumer's writer claim, held through the
notices behind the delete, over records those claims' readings admit. A
missing ref can finish interrupted receipt delivery, while cancellation
between effects leaves the generation marked and suppresses child notices.
Why each step stands where it does is in
`docs/state-machine.md#_handle_umbrella-label-workflowumbrella`.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator.git.snapshots import refs as _snapshot_refs
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.late_split.obligations import LateResource, LateResourceState
from orchestrator.workflow.stages.decomposition import (
    child_claims as _child_claims,
    late_cleanup_proof as _late_cleanup_proof,
    late_cleanup_reading as _late_cleanup_reading,
    late_cleanup_state as _late_cleanup_state,
    late_consumer_release as _late_consumer_release,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan

log = logging.getLogger("orchestrator.workflow")


# The two states `_ordered` writes no `reclaiming` over: the decision, and
# `failed`, which a refused delete leaves and so does a snapshot that could not
# be established (`late_snapshot._refused`), before any decision to reclaim it.
# Both are retryable past the consumer proof, but only for a ref the remote no
# longer has: a decision already carried out has to be finished, while one
# that never reached the remote is still a decision about a ref a consumer may
# have come back for.
_ORDERED = frozenset((
    LateResourceState.RECLAIMING, LateResourceState.FAILED,
))

# The two transport answers that mean the ref is gone: one this call deleted,
# and one an earlier call already had.
_RECLAIMED = frozenset((
    _snapshot_refs.SnapshotOutcome.DELETED,
    _snapshot_refs.SnapshotOutcome.ABSENT,
))


def _reclaim_snapshot(
    walk: _late_cleanup_state._Pass, generation: LateGeneration, ref: str,
) -> LateGeneration:
    """Order, carry out, and announce the reclamation of one snapshot ref.

    Refused outright unless the target IS this generation's ref, whose name is
    re-derived here from the issue being walked and the
    record's own counters, and nothing else is deleted. Otherwise the decision
    is written `reclaiming` before the delete, unless the entry already reads
    `reclaiming` or `failed` (`_ordered`), the consumers are read again under their writer
    claims (`alongside`) immediately ahead of it and held through the receipts
    behind it, and the children of a cycle no close has cancelled are told
    before the entry is closed (`late_consumer_release._release_consumers`).
    """
    issue_number = walk.issue.number
    if not _late_cleanup_reading._our_snapshot(issue_number, generation, ref):
        log.error(
            "issue=#%d recorded snapshot %r is not the ref this generation "
            "preserved; refusing to delete it", issue_number, ref,
        )
        return _late_cleanup_state._recorded(
            generation, _late_cleanup_reading._SNAPSHOT, ref, LateResourceState.FAILED,
        )
    ordered = _ordered(walk, generation, ref)
    with _child_claims.held_children(
        walk.gh, issue_number, generation.obligations.consumers, alongside=True,
    ) as claimed:
        proven = _late_cleanup_reading._consumer_scan(walk.gh, walk.issue, generation)
        if not _may_take(walk, generation, ref, proven, claimed=claimed):
            log.info(
                "issue=#%d is not taking %s this visit: a consumer it records "
                "is live again, held by another writer, or holds a record "
                "admission refuses", issue_number, ref,
            )
            return ordered
        # The scan above is a request per consumer and the probe behind it is
        # another, so the poll can observe the close anywhere in there -- and
        # what stands next is the delete itself. The mark goes down BEFORE it,
        # because a ref that is gone while the record still reads live is a
        # reclamation nothing afterwards can attribute to the cancellation
        # that earned it.
        ordered = _late_cleanup_state._observed_close(walk, ordered)
        return _taken(walk, ordered, ref, proven)


def _may_take(
    walk: _late_cleanup_state._Pass,
    generation: LateGeneration,
    ref: str,
    proven: _ChildScan,
    *,
    claimed: bool,
) -> bool:
    """The last reading before the delete, taken as late as one can be.

    That reading is only a proof where `claimed` -- every consumer's claim is
    held -- and where every consumer's pinned record, read now under those
    claims, is one admission takes; a ref the remote no longer has needs none.

    A refusal leaves the entry `reclaiming` rather than putting it back. The
    decision was taken and not carried out, which is exactly what that state
    means -- and it is read back by the rule that probes the ref before acting
    on it, so a ref still on the remote is kept until the consumers end again.
    """
    if not (claimed and _late_cleanup_proof._reclaimable(walk.state, generation, proven)):
        return _already_gone(walk, generation, ref)
    admitted = _child_claims.admitted_children(walk.gh, walk.issue.number, proven.issues)
    return admitted is not None or _already_gone(walk, generation, ref)


def _taken(
    walk: _late_cleanup_state._Pass, ordered: LateGeneration, ref: str, proven: _ChildScan,
) -> LateGeneration:
    """Carry out a delete this pass has just proved it may take."""
    if _deleted(walk, ordered, ref) not in _RECLAIMED:
        return _late_cleanup_state._recorded(ordered, _late_cleanup_reading._SNAPSHOT, ref, LateResourceState.FAILED)
    # The delete is a request, and what stands immediately behind it is the
    # one cleanup effect that WRITES to somebody else's issue. A close
    # observed inside the delete makes this a cancelled cycle, which owes its
    # children nothing at all -- so the reading is taken before the receipts
    # rather than after them.
    ordered = _late_cleanup_state._observed_close(walk, ordered)
    ordered, told = _late_consumer_release._release_consumers(walk, ordered, ref, proven)
    if not told:
        # The ref is gone and a child still records it. Leaving the entry
        # `reclaiming` is what keeps that obligation alive: it holds the
        # terminal and keeps the sweep visiting, and the next pass finds the
        # ref absent and delivers the receipt it could not.
        return ordered
    return _late_cleanup_state._recorded(ordered, _late_cleanup_reading._SNAPSHOT, ref, LateResourceState.RECONCILED)


def _deleted(
    walk: _late_cleanup_state._Pass, generation: LateGeneration, ref: str,
) -> _snapshot_refs.SnapshotOutcome:
    """Ask the remote to let go of one ref, reading a raise as a refusal.

    The transport answers every refusal it can name, but a caller that must
    RECORD the attempt cannot let one it could not name escape: an exception
    here would abandon the pass with the decision written and nothing said,
    which is the one outcome that produces no typed failure for an operator
    to see. A raise is therefore the same answer a refused push is, and takes
    the same `snapshot_delete_failed` with it.
    """
    try:
        return _snapshot_refs.delete_snapshot_ref(
            walk.spec, walk.spec.target_root,
            ref=ref, sha=generation.candidate_sha,
        )
    except Exception:
        log.exception("snapshot %r delete raised", ref)
        return _snapshot_refs.SnapshotOutcome.REFUSED


def _ordered(
    walk: _late_cleanup_state._Pass, generation: LateGeneration, ref: str,
) -> LateGeneration:
    """Record that this ref is going, before anything makes it so.

    Written once, though, and not on every retry of it. An entry that already
    reads `reclaiming` or `failed` is treated alike and left as it stands,
    though only the first proves a decision: `failed` is also what a snapshot
    that could not be established leaves. Putting
    `reclaiming` over a `failed` entry costs a write, loses the fact that the
    last attempt was refused, and leaves the pass's own outcome write with a
    state to move BACK to. A remote that goes on refusing would otherwise
    alternate the durable state between the two forever, reporting a
    transition on every other visit that nothing actually transitioned.

    The decision still travels forward in memory either way: the entry this
    pass hands on says `reclaiming`, so a delete that lands and a child this
    pass cannot reach still leave the ref recorded as being taken.
    """
    try:
        decided = replace(
            generation, obligations=generation.obligations.with_resource(LateResource(
                kind=_late_cleanup_reading._SNAPSHOT,
                target=ref,
                resource_state=LateResourceState.RECLAIMING,
            )),
        )
    except _formats.InvalidLateValue:
        log.exception("could not order the reclamation of %r", ref)
        return generation
    if not _already_ordered(generation, ref):
        walk.persist(decided)
    return decided


def _already_ordered(generation: LateGeneration, ref: str) -> bool:
    """Whether this ref's entry already reads a state `_ordered` leaves standing."""
    return any(
        entry.resource_state in _ORDERED
        for entry in generation.obligations.resources
        if entry.kind == _late_cleanup_reading._SNAPSHOT and entry.target == ref
    )


def _already_gone(
    walk: _late_cleanup_state._Pass, generation: LateGeneration, ref: str,
) -> bool:
    """Whether an ordered ref the consumers no longer clear is gone anyway.

    One read, and it decides which of two wrongs to avoid. Assuming the ref
    is gone would delete one a reopened child came back for; assuming it is
    there would strand a ledger against a ref nothing can prove either way,
    holding a terminal open forever. Asking answers it, and only in the window
    where the two answers differ -- a decision recorded and the consumers no
    longer unanimous, which is a crash or a refusal followed by a reopen.

    Fails closed. Unreadable, mismatched, or raised all leave the ref held,
    which is the answer that destroys nothing.
    """
    try:
        observed = _snapshot_refs.observed_snapshot_ref(
            walk.spec, walk.spec.target_root,
            ref=ref, sha=generation.candidate_sha,
        )
    except Exception:
        log.exception("could not ask the remote about snapshot %r", ref)
        return False
    return observed == _snapshot_refs.SnapshotOutcome.ABSENT
