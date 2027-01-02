# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The recovery of a base rewrite whose push an interrupted tick already landed, from its observation to its finish.

The recovery (`rewrite_recovery`) reaches this with the remote and the
checkout agreeing on one head past the anchor, which is how a push the dead tick landed
leaves them, whether or not its answer ever came back. The landed head is not sent a second
time and nothing is measured -- what the dead tick still owes is some tail of its
settlement and its finish. The `auto_rebase/` and git owners read the facts and the road is
decided here, in this order: an attempt made for another publication, a checkout that left
the fetched head, a landing the record does not account for, the report of a settled
transfer, then the leased no-op an outstanding permission owes or the plain observation. A
finish that completes drops the anchor -- the only thing that brings this road back to a
publication it could not account for -- so those refusals are asked before the landing is
reported, proved, or finished.

What the finish then does with evidence an earlier one captured, and what the
parks here ask of it first, are in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction").
"""
from __future__ import annotations

import logging

from orchestrator.git.base_sync import rewrite_transport as _rewrite_transport
from orchestrator.git.base_sync.checkpoints import _lands_the_checkpoint
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.rewrite_handoffs import _RewriteCandidate
from orchestrator.workflow.auto_rebase import (
    landed_recovery as _landed_recovery,
    recovery_push as _recovery_push,
    replay_evidence as _replay_evidence,
    replay_publication_parks as _replay_publication_parks,
    replay_transfer_parks as _replay_transfer_parks,
    transfer_permits as _transfer_permits,
    transfers as _transfers,
)
from orchestrator.workflow.auto_rebase.transfer_values import _Handoff
from orchestrator.workflow.engine import (
    rewrite_finish as _finish,
    rewrite_landing_moved as _landing_moved,
    rewrite_publication as _rewrite_publication,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
    late_transfer_telemetry as _transfer_telemetry,
)

log = logging.getLogger("orchestrator.workflow")


def recovers(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _Handoff,
) -> bool:
    """Finish the route behind a push the pull request already carries; whether the recovery owns the tick.

    `carried` says how far the interrupted tick got with the transfer beside
    the attempt, for `completed`'s head. The checkout is read as the candidate
    it stands for before the record is asked to account for the landing, so the
    tree a verdict's landing is held clean is the reading that candidate
    carries. The record a settled transfer is still owed is attempted ahead of
    the finish (`late_transfer_telemetry._reports_a_settled_transfer`).
    False only where the finish found the base advanced past
    the landed head again, and this tick's rebase may go on from it
    (`base_rewrite`).
    """
    if _replay_evidence._made_for_another_publication(context, completed):
        return _replay_publication_parks._park_foreign_publication_recovery(context, completed)
    candidate = _recovery_push._recovered_candidate(context, completed)
    if _left_the_fetched_head(context, completed, candidate):
        return True
    refusal = _landed_recovery._unfinishable(context, completed.head, carried, candidate.checkout.status)
    if refusal:
        return _replay_transfer_parks._park_unfinished_recovery(context, completed, refusal)
    _transfer_telemetry._reports_a_settled_transfer(_gate(context))
    if carried == _Handoff.OUTSTANDING:
        return _settles(context, completed, candidate)
    return _finishes_the_observation(context, completed, candidate)


def _left_the_fetched_head(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    candidate: _RewriteCandidate,
) -> bool:
    """Whether the checkout no longer proves to the head the recovery's fetch classified; logged where it does not.

    What vouches for a landing is asked of that head: the record naming it,
    or the permission bound to it where the record never got to. A checkout
    and a branch somebody moved together since would agree on another head,
    and observed or proved, that head would be announced and routed on a
    voucher it never had. So nothing is made for it -- no park either, since
    a move is no fact about this attempt -- and the next tick's own fetch
    classifies the branch as it then finds it. What an earlier finish
    captured for the fetched head is the one exception: a checkout read on another head is
    movement under it (`rewrite_landing_moved.abandons`), while one whose head could not be
    proved shows no move, so the transaction is proved again over everything else that can be
    read (`rewrite_landing_moved.abandons_unproved`).
    """
    reads = candidate.rewritten_head
    if reads == completed.head:
        return False
    if reads:
        log.warning(
            "issue=#%d the checkout left %.8s, the head PR #%d was fetched standing on, before its landing could be "
            "finished (it now reads %.8s); finishing nothing until a later tick classifies it again",
            context.issue.number, completed.head, context.pr_number, reads,
        )
        _landing_moved.abandons(context)
    else:
        log.warning(
            "issue=#%d the checkout's head could not be proved against %.8s, the head PR #%d was fetched standing "
            "on; finishing nothing until a later tick proves it again",
            context.issue.number, completed.head, context.pr_number,
        )
        _landing_moved.abandons_unproved(context)
    return True


def _finishes_the_observation(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    candidate: _RewriteCandidate,
) -> bool:
    """Read the remote as it stands, pushing nothing, and finish the landing it shows; whether the recovery owns it.

    A remote read anywhere but the landed head -- another commit, or no
    branch at all -- is a landing the finish refuses, and movement under a
    transaction an earlier finish captured for that head, which is abandoned
    first (`rewrite_landing_moved.abandons`) so that no later route takes it,
    even one finding the branch back on the head. An abandonment not known to
    have landed holds the tick before the finish is entered. A remote nobody could
    read established nothing: the finish refuses the landing all the same, and
    abandons the transaction only where proving it again, or the last word
    behind that proof, reads movement
    (`rewrite_finish.finalizes`).
    """
    landing = _rewrite_transport._observes_the_landing(context.spec, context.worktree, candidate)
    left = landing.remote.sha is not None and not landing.landed
    if left and not _landing_moved.abandons(context):
        return True
    return _finish.finishes_the_recovery(context, landing)


def _settles(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    candidate: _RewriteCandidate,
) -> bool:
    """Receipt the landing through the leased no-op that proves it, and finish what it proved.

    Entered on the anchor and named against the landed commit, as the
    interrupted tick entered it: the anchor is the head the permit was granted
    against, and a pull request standing on the rewrite instead is this
    issue's own push having landed, which the debt the grant recorded is what
    lets the entry freeze.

    There is nothing to measure on this road, for the reasons
    `transfer_permits._permits_the_publication` gives, so the gate is held to
    the permit, and the permit decides whether the permission may be spent.
    A hold with no permit refused keeps the attempt for a later tick, so a
    transaction an earlier finish captured for the head is proved again ahead of
    the hold's write (`rewrite_landing_moved.abandons_unproved`), and one whose
    abandonment is not known to have landed writes no hold and is left to a
    later tick.
    """
    landed = completed.head
    if not _transfer_permits._permits_the_publication(context, landed):
        return _replay_transfer_parks._park_unfinished_recovery(
            context, completed, _landed_recovery._REFUSED_PERMIT,
        )
    push = _rewrite_publication.CandidatePush(candidate)
    published = _late_push._publishes(
        _gate(context),
        completed.branch,
        _late_gate_models._Entered(
            head=context.pending_pre_rebase_sha, reconciling=True, candidate=landed, permit_only=True,
        ),
        transport=push,
    )
    if published.held and not published.refused:
        if _landing_moved.abandons_unproved(context):
            _lands_the_checkpoint(context.gh, context.issue, context.state, "recording the gate's hold")
        return True
    unsettled = _unsettled(context, landed, published, push)
    if unsettled:
        return _replay_transfer_parks._park_unfinished_recovery(context, completed, unsettled)
    return _finish.finishes_the_recovery(context, push.landing)


def _unsettled(
    context: _AutoRebaseRecoveryContext,
    landed: str,
    published: _late_push._PushedCandidate,
    push: _rewrite_publication.CandidatePush,
) -> str:
    """Why the leased no-op settled nothing -- refused by the gate, not landed, or its verdict left behind -- or "".

    A permit the gate refused publishes nothing, and measuring is the one
    thing this road may not fall back on. A no-op that did not land proved
    nothing at the remote. And one that landed with the verdict still where it
    was left the permission outstanding, which only the rotation read back can
    tell.
    """
    if published.refused:
        return _landed_recovery._REFUSED_PERMIT
    if push.landing is None or not published.landed:
        return _landed_recovery._REFUSED_NO_OP
    if not _transfers._rotated_onto(context.state, landed):
        return _recovery_push._UNROTATED.format(published=landed)
    return ""


def _gate(context: _AutoRebaseRecoveryContext) -> _late_gate_models._Gate:
    """The size gate's subject for this recovery's issue and checkout."""
    return _late_records._gate(context.gh, context.spec, context.issue, context.state, context.worktree)
