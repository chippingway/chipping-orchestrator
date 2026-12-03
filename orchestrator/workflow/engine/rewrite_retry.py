# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The retry of a replay an interrupted tick made and never published, from its candidate to its finish.

The recovery (`rewrite_recovery`) reaches this with a checkout the pull
request is not standing on and every refusal ahead of a retry already asked,
and this is the workflow's road from there to the issue's next stage. The git
owner reads the candidate the attempt left (`git/base_sync/recovery_push.py`):
the replay in the checkout, the anchor its lease is pinned to, the publication
and stage the attempt recorded, and the remote head the recovery verified.
Every decision about it is made here, in the order the recovery has always
kept:

- A checkout git names uncommitted paths in is reset, cleaned, and parked:
  those paths would ride the push.
- An ordinary replay is measured before it is published, like every other
  push onto a pull request the remote already carries. A replay of a commit
  an adjudication accepted is the one candidate that may be published without
  a reading, and only on the transfer permit: a permission the interrupted
  grant left, or the evidence re-derived for a grant the crash came before
  (`git/base_sync/transfer_evidence.py`). Where the attempt record names no
  head, the transfer is the only voucher there is, and evidence that will not
  assemble parks rather than falling through to the cumulative reading --
  measuring a commit says how big it is, never whose it is.
- Where there is such a transfer, the permit is the whole of what may let the
  push out. It is asked before the gate (`git/base_sync/transfer_permits.py`)
  and the gate is told the same, so a refusal on either side of that seam is
  a reset and a park rather than the cumulative reading, which on this road
  would force-push a replay nothing vouched for and finish the route with the
  verdict still on the commit a human ruled on. One refusal is not that: a
  replay the attempt's own record names, whose evidence was re-derived because
  the crash came before any grant, is vouched for by the record, and a permit
  refusing it is a changed contribution -- the very candidate the interrupted
  publication would have measured. So it is measured here too, with the
  evidence handed to the gate as that publication hands it, and an oversized
  one goes to a fresh adjudication with its replay standing rather than being
  reset away.
- The push the gate licenses is the git owner's publication of exactly that
  candidate under the anchor's lease, through the transport the ordinary
  publication pushes with (`rewrite_publication.CandidatePush`). The receipt,
  the debt it settles, the exemption it rotates, and the proof of the checkout
  behind it stay the gate's own (`stages/implementing/late_push.py`).
- A hold that handed the replay to an adjudication hands the attempt over
  with it (`rewrite_takeover`), as the ordinary publication does, and a park
  the gate takes keeps it. The reply that brought the attempt back, where it
  only asked for the retry, is recorded read in whatever the gate writes
  (`rewrite_replies`), so an adjudication never takes it for guidance.
- A publication that sent nothing or did not land resets the checkout onto
  the anchor and parks. One that landed with the verdict left behind -- a
  permit that stopped holding inside the gate -- parks with HEAD and the
  anchor where they stand. Every other landing is handed to the one finish
  every landing gets (`rewrite_finish.finishes_the_recovery`), on its
  recovery road and with the human reply that brought the attempt back,
  which it spends -- the same hand a push the recovery finds already landed
  is finished through (`rewrite_landed`).

Run under the issue writer claim the base refresh (`base_refresh`) takes
before the issue is read and holds through the route.
"""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator.git.base_sync import (
    attempts as _attempts,
    checkpoints as _checkpoints,
    outcomes as _outcomes,
    recovery_push as _recovery_push,
    replay_transfer_parks as _replay_transfer_parks,
    transfer_evidence as _transfer_evidence,
    transfer_permits as _transfer_permits,
    transfers as _transfers,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.rewrite_handoffs import _RewriteCandidate
from orchestrator.git.base_sync.state import _AWAITING_HUMAN, _PARK_REASON
from orchestrator.git.base_sync.transfer_values import _Handoff
from orchestrator.workflow.engine import (
    rewrite_finish as _finish,
    rewrite_fix_hold as _fix_hold,
    rewrite_publication as _rewrite_publication,
    rewrite_replies as _rewrite_replies,
    rewrite_takeover as _takeover,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_push as _late_push,
    late_records as _late_records,
)
from orchestrator.workflow.state import WorkflowLabel

# The fields staging a released retry touches: the reply read on the shared
# watermark and the requirements baseline, and the park that reply answered.
_RELEASE_FIELDS = (_rewrite_replies._FLOOR, _rewrite_replies._BASELINE, _AWAITING_HUMAN, _PARK_REASON)


@dataclass(frozen=True)
class _StagedRelease:
    """The pin a released retry was staged over, and the fields as they stood before the staging."""

    synced: str | None
    fields: tuple[tuple[str, object], ...]

    def unstages(self, state) -> None:
        """Put the staged fields back, where no write has landed them since."""
        if state.synced == self.synced:
            for key, before in self.fields:
                state.set(key, before)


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
    transfer is the only thing that can vouch for this checkout. A permission
    this route's own grant already persisted is that evidence rather than the
    absence of it, so it licenses the road exactly as the re-derived rewrite
    does -- save that a refusal of the re-derived rewrite, for a replay the
    record names, is measured as the publication this retries would have
    measured it rather than reset away. False only where the finish left the
    landed head behind a base that has advanced again, and this tick's rebase
    goes on from it once the refresh's selection, asked again over the retired
    attempt, lets it (`base_rewrite`).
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
    # measured past a refusal: a standing permission and a replay in flight
    # have nothing else to vouch for them.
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

    A gate that held the candidate -- parked it, or handed it to an
    adjudication -- owns the issue from there, so nothing is announced or
    routed; its park's flags are landed as the gate left them, as the
    attempt's checkpoint (`git/base_sync/checkpoints._lands_the_checkpoint`), and
    only once that write landed is the attempt offered to the adjudication
    the hold may have left (`rewrite_takeover`), whose proof is what tells
    that hold from a park.

    The reply that released this recovery, where it only asked for the
    retry, is staged read before the gate, and the park it answered is
    staged down beside it (`attempts._retires_its_park`), so whichever write
    lands first -- the gate's approval ahead of the push included -- carries
    both: no crash can leave the park gone with the reply still waiting for
    the adjudication as guidance, and no write can spend the reply with the
    park still standing, which nothing would release again. A hold that
    decided nothing -- a verified report's re-read that did not return, or a
    pin that moved under it, before anything was measured -- writes nothing,
    so the reply stays pending and the next poll retries on it; one behind
    the gate's write leaves the attempt released, and the next poll retries
    it with no reply needed.

    A fixing replay whose report describes it is not reset as a failed push
    where the transport could not read HEAD before the push
    (`rewrite_fix_hold.holds_an_unread_push`): nothing was sent, and the
    anchor, the report and the checkout are kept for the next poll. One whose
    report the fix decision refused (`needs_report`) is not a hold to land:
    the anchor keeps the fixing stage from the developer who could report, so
    it parks for the anchor's repair (`rewrite_fix_hold.parks_the_held_fix`),
    one notice per anchor, with the staged reply put back where nothing has
    landed it, so the reply stays pending.
    """
    release = _stages_the_release(context)
    push = _rewrite_publication.CandidatePush(candidate)
    published = _late_push._publishes(
        _late_records._gate(context.gh, context.spec, context.issue, context.state, context.worktree),
        completed.branch,
        entered,
        transport=push,
        check_fix_report=context.label == WorkflowLabel.FIXING,
    )
    if published.refused:
        return _replay_transfer_parks._park_refused_permit_recovery(context, completed)
    if published.held:
        return _keeps_the_hold(context, published, release)
    landing = push.landing
    if landing is None or not published.landed:
        held = _fix_hold.holds_an_unread_push(context, landing)
        return held or _outcomes._park_failed_recovery_push(context, completed)
    if entered.permit_only and not _transfers._rotated_onto(context.state, completed.head):
        return _replay_transfer_parks._park_unfinished_recovery(
            context, completed, _recovery_push._UNROTATED.format(published=completed.head),
        )
    return _finish.finishes_the_recovery(context, landing)


def _stages_the_release(context: _AutoRebaseRecoveryContext) -> _StagedRelease:
    """Stage the reply that released this retry read, with its park down; what the staging was over."""
    state = context.state
    before = tuple((key, state.get(key)) for key in _RELEASE_FIELDS)
    release = _StagedRelease(state.synced, before)
    released = _rewrite_replies.released_by(state, context.unparking_consumed_max)
    _rewrite_replies.records_the_retry(context.gh, context.issue, state, released)
    if released is not None:
        _attempts._retires_its_park(state)
    return release


def _keeps_the_hold(
    context: _AutoRebaseRecoveryContext, published: _late_push._PushedCandidate, release: _StagedRelease,
) -> bool:
    """Land the gate's hold as the attempt's checkpoint, and offer the attempt to an adjudication it left.

    A hold that decided nothing (`undecided`) is not landed at all: its write
    would spend the reply staged for the decision, and the park it would
    leave standing would have nothing left to release it. A hold for the
    fix's report (`needs_report`) parks for the anchor's repair instead, with
    the `release` staged for the decision put back where nothing landed it.
    """
    if published.needs_report:
        release.unstages(context.state)
        _fix_hold.parks_the_held_fix(context)
        return True
    landed = not published.undecided and _checkpoints._lands_the_checkpoint(
        context.gh, context.issue, context.state, "recording the gate's hold",
    )
    if landed:
        _takeover.takes_over(context.gh, context.issue, context.state)
    return True
