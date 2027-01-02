# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The retry of a replay an interrupted tick made and never published, from its candidate to its finish.

The recovery (`rewrite_recovery`) reaches this with a checkout the pull request
is not standing on and every refusal ahead of a retry already asked. What is
decided here is what may let the push out: the size gate's measurement, as for
any other push onto a pull request, or the transfer permit alone where one
holds. Where a transfer is all that vouches for the replay, a refused permit
parks it rather than having it measured
(`git/base_sync/replay_transfer_parks.py`). The candidate is pushed as the
ordinary publication pushes one (`rewrite_publication.CandidatePush`). The
road, and what a permit refused after a crash comes to, are in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

from orchestrator.git.base_sync import (
    checkpoints as _checkpoints,
    outcomes as _outcomes,
    recovery_push as _recovery_push,
    replay_transfer_parks as _replay_transfer_parks,
    transfers as _transfers,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.rewrite_handoffs import _RewriteCandidate
from orchestrator.git.base_sync.transfer_values import _Handoff
from orchestrator.workflow.auto_rebase import (
    transfer_evidence as _transfer_evidence,
    transfer_permits as _transfer_permits,
)
from orchestrator.workflow.engine import (
    rewrite_finish as _finish,
    rewrite_publication as _rewrite_publication,
    rewrite_replies as _rewrite_replies,
    rewrite_takeover as _takeover,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)


def retries(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _Handoff = _Handoff.NOTHING,
    *,
    permit_alone: bool = False,
) -> bool:
    """Publish the replay `completed` verified and finish what landed; whether the recovery owns the tick.

    `carried` says how far the interrupted tick got with the transfer it was
    making, and `permit_alone` says the attempt record names no head -- the
    process died between `git rebase` and the write after it -- so the
    transfer is the only thing that can vouch for this checkout, and evidence
    that will not assemble parks. A permission this route's own grant already
    persisted is that evidence rather than the absence of it, so it licenses
    the road exactly as the re-derived rewrite does -- save that a refusal of
    the re-derived rewrite, for a replay the record names, is measured as the
    publication this retries would have measured it rather than reset away.
    False only where the finish left the landed head behind a base that has
    advanced again, and this tick's rebase may go on from it (`base_rewrite`).
    """
    candidate = _recovery_push._recovered_candidate(context, completed)
    dirty = candidate.checkout.status.paths
    if dirty:
        return _outcomes._park_dirty_recovery(context, completed, list(dirty))
    rewrite = _transfer_evidence._reconstructed(context, completed.head, carried)
    licensed = rewrite is not None or carried == _Handoff.OUTSTANDING
    if permit_alone and not licensed:
        return _replay_transfer_parks._park_unproven_replay_recovery(context, completed)
    permit_only = licensed and _transfer_permits._permits_the_publication(context, completed.head, rewrite)
    # Only a replay the record names, with evidence nobody granted on, is
    # measured past a refusal (`transfer_permits._permits_the_publication`).
    if licensed and not permit_only and (permit_alone or rewrite is None):
        return _replay_transfer_parks._park_refused_permit_recovery(context, completed)
    return _publishes(context, completed, candidate, _late_gate_models._Entered(
        head=context.pending_pre_rebase_sha,
        reconciling=True,
        # The head this recovery verified against the remote, and the one the
        # finish records as published. The gate proves the checkout again, and
        # a commit that landed between the two readings would be the one
        # pushed while the notice and the event named this one -- so it is
        # bound, and a moved checkout refuses instead.
        candidate=completed.head,
        rewrite=rewrite,
        permit_only=permit_only,
    ))


def _publishes(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    candidate: _RewriteCandidate,
    entered: _late_gate_models._Entered,
) -> bool:
    """Reissue the interrupted push through the gate, and answer for what it came to.

    A publication held without its permit refused does not reach the finish,
    even where its push landed and the checkout proof behind it refused the
    handoff. A write of the state as the hold left it is asked for as the
    attempt's checkpoint (`git/base_sync/checkpoints._lands_the_checkpoint`), and
    only once that write landed is the attempt offered to the adjudication
    the hold may have left (`rewrite_takeover`). A permit the gate refused, and a
    push neither held nor landed, each take the reset-and-park tail
    (`git/base_sync/persistence._reset_clear_and_park`). A push licensed by the
    permit that landed, not held, with the verdict left behind parks with HEAD
    and the anchor where they stand.

    The leading retries among the replies that released this recovery are staged
    read before the gate, so they land no later than the write that takes their
    park down (`rewrite_replies.records_the_retry`).
    """
    _rewrite_replies.records_the_retry(
        context.gh, context.issue, context.state,
        _rewrite_replies.released_by(context.state, context.unparking_consumed_max),
    )
    push = _rewrite_publication.CandidatePush(candidate)
    published = _late_push._publishes(
        _late_records._gate(context.gh, context.spec, context.issue, context.state, context.worktree),
        completed.branch,
        entered,
        transport=push,
    )
    if published.refused:
        return _replay_transfer_parks._park_refused_permit_recovery(context, completed)
    if published.held:
        if _checkpoints._lands_the_checkpoint(context.gh, context.issue, context.state, "recording the gate's hold"):
            _takeover.takes_over(context.gh, context.issue, context.state)
        return True
    landing = push.landing
    if landing is None or not published.landed:
        return _outcomes._park_failed_recovery_push(context, completed)
    if entered.permit_only and not _transfers._rotated_onto(context.state, completed.head):
        return _replay_transfer_parks._park_unfinished_recovery(
            context, completed, _recovery_push._UNROTATED.format(published=completed.head),
        )
    return _finish.finishes_the_recovery(context, landing)
