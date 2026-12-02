# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The recovery an interrupted automatic PR base rewrite is owed, in the order it has always been asked.

An attempt an earlier tick anchored and never finished is answered before any
new rebase of the branch begins, and the workflow's base-rewrite coordinator
(`base_rewrite`) hands it here (`decides`). What is decided here is the road
and the order; every fact a road is chosen on is a git owner's, and so is
every road that ends the attempt without publishing or finishing anything --
a clear, or a park. Both roads that reach a landing -- a retry, and a push
found already landed -- hand it to the one finish every landing gets
(`rewrite_finish`):

- A label the refresh does not drive is answered first, with a clear or a
  park and nothing fetched (`git/base_sync/replay_cleanup.py`).
- An anchor carrying none of the terms every attempt records beside it --
  the pull request and the stage -- is an incomplete transaction no attempt
  this build makes leaves, and nothing says which publication it belongs to:
  it parks once with every record kept, and nothing is fetched, pushed,
  reset, cleared, or finished (`git/base_sync/replay_publication_parks.py`).
  So does the fail-closed abort over a checkout whose lag would not count.
- The branch is fetched and the checkout read (`git/base_sync/snapshot.py`).
  On a fix whose report describes the replay, a HEAD that reading could not
  take, or took off the replay, holds the tick before anything is classified,
  with nothing reset -- the moved one parked with the anchor's repair notice
  (`rewrite_fix_hold.py`). A checkout still standing on the anchor is the unstarted attempt's clear,
  which -- once its write landed, and only then -- lets this tick's rebase go
  on wherever the refresh's selection, asked again with the anchor down, lets
  it (`base_rewrite`), or the rollback's park.
- Before any road a snapshot it read chooses is taken, the verification
  transaction an earlier finish of the attempt captured -- the one under the
  receipt it put on the attempt, which a finish records before it announces
  anything, so no announcement mark need be down -- is abandoned where the
  remote or the checkout reads a head off it
  (`rewrite_landing_moved`): every road but the landed one clears, resets, or
  parks the attempt without taking that transaction's route, and the landing
  it was captured for has moved under it. The checkout the fetch read is
  asked about before the remote head completes the snapshot, so a completion
  that fails into an abort cannot take that movement with it. A head nobody
  could read moved nothing, so the transaction is kept for the reset such a
  road takes. An
  abandonment that did not land holds the tick instead, with nothing reset,
  cleared, or parked, so the attempt stands for the next tick to abandon it
  again. That receipt, not the replay the attempt's record names -- which
  may not be written yet -- says the transaction is this attempt's; any
  other is another road's and is kept as it stands. A snapshot nobody could
  take
  ends in the git owner's abort, which resets the checkout onto the anchor and
  clears the attempt; a reset that landed is itself movement, so the
  transaction is abandoned on the state the park writes, in the one write
  that releases the attempt, or neither is written. The same abort over a
  checkout whose lag against base could not be counted is taken here too
  (`answers_an_unreadable_checkout`), carrying the same answer. A park that
  keeps the attempt instead -- that abort or any road behind a reset that did
  not land, a label the refresh does not drive, a landing its record refuses --
  is left for a human's reply, so the git owner has the transaction proved
  again before it (`rewrite_landing_moved.abandons_unproved`), over readings
  no failed fetch is needed for, and abandoned where anything it rests on
  moved; one whose abandonment did not land is not parked at all.
- The remote head completes the comparison, and how far the transfer beside
  the attempt got is read off the comment (`git/base_sync/transfers.py`).
  Every road off that comparison opens on a write or a push decided on the
  attempt -- the gate's records, a settled transfer's report, the push itself
  -- so the comment is asked first whether it still spells the attempt and its
  evidence as the tick last confirmed them
  (`git/base_sync/checkpoints._still_owns_the_attempt`); one that does not
  holds the tick with nothing pushed, reset, relabelled, or written.
- A remote standing on the checkout is a push that already landed, and the
  road that finishes it without pushing again is the workflow's own
  (`rewrite_landed`).
- A remote that is not is a replay nothing published, the road this owner
  answers. It is refused for a foreign publication, a finish already
  announced, a rollback, a transfer nobody can vouch for, and a checkout the
  record disowns, in that order (`git/base_sync/replay_refusals.py`). Past
  those it is retried (`rewrite_retry`) where the record names the checkout
  over a remote still on the anchor, or where the transfer vouches for a
  replay the attempt never got to record. Anything else is read off the
  counts: a pair of zeros over two heads that disagree and a remote with
  commits of its own park, and a strictly-ahead branch is retried under the
  anchor's lease.

Run under the issue writer claim the base refresh (`base_refresh`) takes
before the issue is read and holds through the route; nothing here asks for
one of its own. That claim is what makes the recovery's own writes -- an
abandonment, a clear, a park, a gate's hold -- checkpoints of one sequence:
each lands over the reading the last one confirmed
(`git/base_sync/checkpoints._lands_the_checkpoint`), and one that did not land,
or met an attempt or evidence record moved without the recovery, stops the
road with nothing put back for the next tick's reading to take up.
"""
from __future__ import annotations

from dataclasses import replace
from functools import partial

from orchestrator.git.base_sync import (
    outcomes as _outcomes,
    recovery as _recovery,
    recovery_holds as _recovery_holds,
    replay_cleanup as _replay_cleanup,
    replay_evidence as _replay_evidence,
    replay_refusals as _replay_refusals,
    snapshot as _snapshot,
    transfers as _transfers,
)
from orchestrator.git.base_sync.checkpoints import _still_owns_the_attempt
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseDecision,
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.replay_checkout_parks import _park_rolled_back_recovery
from orchestrator.git.base_sync.replay_publication_parks import _park_termless_recovery
from orchestrator.git.base_sync.state import _AWAITING_HUMAN, _PR_REFRESH_DETOUR_LABELS
from orchestrator.git.base_sync.transfer_values import _Handoff
from orchestrator.workflow.engine import (
    rewrite_fix_hold as _fix_hold,
    rewrite_landed as _rewrite_landed,
    rewrite_landing_moved as _landing_moved,
    rewrite_landing_records as _landing_records,
    rewrite_retry as _rewrite_retry,
)


def decides(
    context: _AutoRebaseContext, consumed_comment_id: int | None,
) -> _AutoRebaseDecision:
    """Run the recovery a pinned anchor is owed, and say whether this tick's rebase may go on.

    A recovery that answered the anchor -- finished it, parked it, or found
    nothing it could verify -- owns the tick. One that let it go on did so
    over a head the base may still be ahead of, with the anchor down -- so the
    coordinator asks the refresh's selection again before its rebase
    (`base_rewrite`) -- and the trusted reply that released a park this
    refresh left goes on with it only while that park still stands: a
    recovery that took the park down spent the reply, and the rebase behind it
    may not spend it again.
    """
    if not context.pending_pre_rebase_sha:
        return _AutoRebaseDecision(True, consumed_comment_id)
    if recovers(_recovery._recovery_context(context, consumed_comment_id)):
        return _AutoRebaseDecision(should_continue=False)
    if not context.state.get(_AWAITING_HUMAN):
        consumed_comment_id = None
    return _AutoRebaseDecision(True, consumed_comment_id)


def answers_an_unreadable_checkout(context: _AutoRebaseContext, consumed_comment_id: int | None) -> bool:
    """Take the git owner's fail-closed abort over a checkout whose lag against base could not be counted.

    No road below can classify that checkout, so the refresh takes the abort
    directly (`git/base_sync/recovery_holds._answers_an_unreadable_checkout`).
    Its reset is movement like any recovery road's, so it is handed the same
    answer to it (`rewrite_landing_moved.abandons_over_the_reset`): the
    verification transaction a finish of the attempt captured -- the one under
    the receipt on the attempt, announced or not -- goes in the write that
    releases the attempt, or neither does.
    """
    recovering = replace(
        _recovery._recovery_context(context, consumed_comment_id),
        proves_before_a_park=_landing_moved.abandons_unproved,
    )
    if recovering.pending_rewrite.carries_no_terms:
        return _park_termless_recovery(recovering)
    return _recovery_holds._answers_an_unreadable_checkout(
        context,
        consumed_comment_id,
        settles_over_a_reset=partial(_landing_moved.abandons_over_the_reset, context),
        proves_before_a_park=_landing_moved.abandons_unproved,
    )


def recovers(context: _AutoRebaseRecoveryContext) -> bool:
    """Route an interrupted auto-rebase on the record it left; whether the recovery owns the tick.

    Three steps, in order, each answered by what the attempt and its transfer
    left rather than by the label, HEAD, and the counts alone: an ineligible
    label keeps any record a clear would strand, an unmoved HEAD is the
    shortcut only for an attempt that never started, and a checkout the pull
    request is not standing on is classified off the pair of SHAs the attempt
    recorded and how far the transfer beside them got. False only where HEAD
    still stands on the anchor of an attempt that never started, and the
    ordinary rebase goes on from it on this same tick -- or where a finish
    left a landed head the base has advanced past again -- each with the
    anchor down, so the refresh's selection is asked again ahead of that
    rebase.

    Every road that resets the checkout drops the attempt in one write -- the
    park's record, landed as the attempt's checkpoint -- and the recovery's
    answer to that movement rides it: the context the roads
    are handed carries `rewrite_landing_moved.abandons_over_the_reset`, which
    the git owner asks once a reset landed and before the drop -- and the
    proof every park that keeps the attempt asks first
    (`rewrite_landing_moved.abandons_unproved`).
    """
    owing = replace(
        context,
        settles_over_a_reset=partial(_landing_moved.abandons_over_the_reset, context),
        proves_before_a_park=_landing_moved.abandons_unproved,
    )
    if owing.label not in _PR_REFRESH_DETOUR_LABELS:
        return _replay_cleanup._answers_an_ineligible_label(owing)
    if owing.pending_rewrite.carries_no_terms:
        return _park_termless_recovery(owing)
    observed = _snapshot._fetch_recovery_snapshot(owing)
    if observed is None or _fix_hold.holds_the_fetched_replay(owing, observed):
        return True
    if observed.local_head and observed.local_head == owing.pending_pre_rebase_sha:
        return _routes_an_unmoved_head(owing, observed)
    return _routes_the_comparison(owing, observed)


def _routes_an_unmoved_head(
    context: _AutoRebaseRecoveryContext,
    observed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Route a checkout standing on the anchor, once nothing a finish of the attempt captured stands.

    Every road from here clears or resets the attempt, so the transaction an
    earlier finish captured -- the one under the receipt on the attempt,
    announced or not -- is abandoned first, and
    one the abandonment could not retire holds the tick with the attempt
    standing (`rewrite_landing_moved.abandons_off_the_landing`).
    """
    if not _landing_moved.abandons_off_the_landing(context, observed):
        return True
    return _replay_cleanup._finish_an_unmoved_head(context, observed)


def _routes_the_comparison(
    context: _AutoRebaseRecoveryContext,
    observed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Route a changed-head recovery on the record and the compare together.

    Two classifications rather than one, taken together because the answer is
    the pair. Where the REMOTE stands says which effect the dead tick got as
    far as -- still on the anchor and the push never went out, on the rewrite
    and it did, anywhere else and somebody moved the branch out of band. What
    the pinned comment CARRIES says which of the transfer's own writes it got
    as far as, and both roads are handed it: the evidence a permit is decided
    on where something is left to publish, and the account a landed head is
    finished against where nothing is. It costs no git and no request.

    The unpublished road is answered by exact SHAs rather than by the
    ahead/behind counts, and for the interrupted rebase that is the whole
    difference between finishing and parking. A rebase REPLAYS the branch: the
    commit the pull request still carries is on no local history afterwards,
    so git counts the branch as behind its own publication -- ahead by the
    replay and the base it moved onto, behind by the object it replaced. Read
    off those counts, the canonical pre-push recovery is indistinguishable
    from a remote somebody else pushed to, and the tick that only ever needed
    to reissue its push parks instead. What tells them apart is the pair of
    heads the attempt itself recorded: the anchor the remote must still be
    standing on, and the replay the checkout must still be.

    The transaction a finish of the attempt captured -- the one under the
    receipt on the attempt, whether or not any mark is down -- is abandoned
    off each snapshot before anything is taken on it
    (`rewrite_landing_moved.abandons_off_the_landing`): the checkout the fetch
    read, ahead of the remote head that completes it -- whose reading may
    fail into an abort whose reset fails too, which would park the attempt
    with the transaction kept over a checkout already read moving -- and then
    the remote head the completion read.

    Each road from there opens on a write or a push decided on the attempt,
    some of them -- the gate's, a settled transfer's report -- writing the
    tick's state whole, which would put the tick's reading back over an
    attempt or evidence record moved by no write of this recovery's. So the
    comment is asked once more whether it spells those records as the tick
    last confirmed them, and one that does not holds the tick, the comment
    left as it stands (`git/base_sync/checkpoints._still_owns_the_attempt`).
    """
    if not _landing_moved.abandons_off_the_landing(context, observed):
        return True
    completed = _snapshot._complete_recovery_snapshot(context, observed)
    if completed is None:
        return True
    owned = _landing_moved.abandons_off_the_landing(context, completed) and _still_owns_the_attempt(
        context.gh, context.issue, context.state, "taking the road the comparison chose",
    )
    if not owned:
        return True
    carried = _transfers._carried_by(context, completed.head)
    if completed.local_head and completed.local_head == completed.remote_head:
        return _rewrite_landed.recovers(context, completed, carried)
    return _routes_an_unpublished_head(context, completed, carried)


def _routes_an_unpublished_head(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _Handoff,
) -> bool:
    """Route a checkout the pull request is not standing on.

    What survives every refusal beside this is the retry the anchor exists
    for -- reached on the pair of heads the attempt recorded, on the
    transfer that vouches for a replay the attempt was still recording, or,
    for a remote neither of them accounts for, on the counts over an attempt
    whose terms stand with no replay recorded yet -- one that recorded no
    terms at all was parked at entry (`recovers`). Where the transfer is the
    only voucher, it is the only thing the retry may publish on.

    Never over a replay a finish of this attempt already recorded evidence
    for (`rewrite_landing_records.saw_land`): a finish records it only once it
    has seen that push land, and resolves it before the announcement mark is
    written, so a remote off such a replay is a publication somebody rolled
    back out of band, not one never made. It parks as the rollback it is,
    with nothing pushed over it.
    """
    refused = _replay_refusals._refused_before_the_retry(context, completed, carried)
    if refused is not None:
        return refused
    if _landing_records.saw_land(context.state, completed.head):
        return _park_rolled_back_recovery(context, completed)
    in_flight = _replay_evidence._is_an_attempt_in_flight(context, completed, carried)
    if in_flight or _replay_evidence._is_this_attempts_rewrite(context, completed):
        return _rewrite_retry.retries(context, completed, carried, permit_alone=in_flight)
    return _routes_a_moved_remote(context, completed, carried)


def _routes_a_moved_remote(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _Handoff,
) -> bool:
    """Route a remote neither SHA this recovery holds accounts for.

    Reached once the pull request is proved to be standing on neither the
    rewrite this branch carries nor the anchor the rebase pinned before git
    ran, or once nothing on the comment can say the checkout is this
    attempt's -- so whatever is on either side arrived from somewhere the
    record does not describe. The counts are what is left to tell those
    apart, and they answer the question they were always about: a pair of
    zeros over two heads that disagree is a reading that did not happen, a
    remote with commits of its own is one a force-push would drop, and a
    strictly-ahead branch is a lease this recovery may still try -- the push
    is pinned to the anchor, so a remote that is not on it refuses the
    publication rather than being overwritten.
    """
    if completed.ahead == 0 and completed.behind == 0:
        return _outcomes._reject_unknown_recovery_comparison(context, completed)
    if completed.behind > 0:
        return _outcomes._park_diverged_recovery(context, completed)
    return _rewrite_retry.retries(context, completed, carried)
