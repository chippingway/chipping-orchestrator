# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The recovery an interrupted automatic PR base rewrite is owed: its roads, and the order they are asked in.

An attempt an earlier tick anchored and never finished is answered before any
new rebase of the branch begins. What is decided here is the road and the order;
the facts a road is chosen on are read through the git owners, save what the
evidence records say an earlier finish did (`rewrite_landing_records`), and the
clear, the refusals, and the parks a road ends in short of a landing are the
`auto_rebase/` owners'. The two roads that reach a landing --
a retry (`rewrite_retry`), and a push found already landed (`rewrite_landed`) --
share one finish for what they neither hold nor park.

The recovery's own writes -- an abandonment, a clear, a park, a gate's hold --
are checkpoints of one sequence (`git/base_sync/checkpoints.py`): one that did
not land, or met an attempt or evidence record moved without the recovery,
stops the road. What each road guarantees is in
`docs/state-machine.md#base-refresh` ("Base refresh"), and what each does with
evidence an earlier finish captured in `docs/state-machine.md#pinned-state`
("The verification-evidence transaction").
"""
from __future__ import annotations

from dataclasses import replace
from functools import partial

from orchestrator.git.base_sync import (
    checkpoints as _checkpoints,
    recovery as _recovery,
    replay_evidence as _replay_evidence,
    transfers as _transfers,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseDecision,
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.state import _PR_REFRESH_DETOUR_LABELS
from orchestrator.git.base_sync.transfer_values import _Handoff
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import (
    outcomes as _outcomes,
    recovery_holds as _recovery_holds,
    replay_cleanup as _replay_cleanup,
    replay_refusals as _replay_refusals,
    snapshot as _snapshot,
)
from orchestrator.workflow.auto_rebase.replay_checkout_parks import _park_rolled_back_recovery
from orchestrator.workflow.auto_rebase.replay_publication_parks import _park_termless_recovery
from orchestrator.workflow.engine import (
    rewrite_landed as _rewrite_landed,
    rewrite_landing_moved as _landing_moved,
    rewrite_landing_records as _landing_records,
    rewrite_retry as _rewrite_retry,
)


def decides(
    context: _AutoRebaseContext, consumed_comment_id: int | None,
) -> _AutoRebaseDecision:
    """Run the recovery a pinned anchor is owed, and say whether this tick's rebase may go on.

    With no anchor there is none to run, and the rebase goes on with the reply it
    was handed. A recovery that routed the landed head, parked the attempt, or
    could go no further over it owns the tick. One that let the tick go on did so
    with the anchor down, and the trusted reply that released a park this
    refresh left goes on with it only while that park still stands: a
    recovery that took the park down spent the reply, and the rebase behind it
    may not spend it again.
    """
    if not context.pending_pre_rebase_sha:
        return _AutoRebaseDecision(True, consumed_comment_id)
    if recovers(_recovery._recovery_context(context, consumed_comment_id)):
        return _AutoRebaseDecision(should_continue=False)
    if not context.state.get(_pinned_keys.AWAITING_HUMAN):
        consumed_comment_id = None
    return _AutoRebaseDecision(True, consumed_comment_id)


def answers_an_unreadable_checkout(context: _AutoRebaseContext, consumed_comment_id: int | None) -> bool:
    """Take the fail-closed abort over a checkout whose lag against base could not be counted.

    No road below can classify that checkout, so the refresh takes the abort
    directly (`auto_rebase/recovery_holds._answers_an_unreadable_checkout`),
    with the answers `recovers` hands its own roads. An attempt that recorded no
    terms is left to its own park instead, with nothing reset or cleared.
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

    In order: an ineligible label is answered with nothing fetched and keeps any record a clear
    would strand; an anchor with no terms beside it parks, since nothing says which publication it
    belongs to; an unmoved HEAD is the shortcut only for an attempt that never started; and a
    checkout that moved is classified off the pair of SHAs the attempt recorded, how far the
    transfer beside them got, and past both the counts. False only where HEAD
    still stands on the anchor of an attempt that never started, and the
    ordinary rebase may go on from it on this same tick -- or where a finish
    left a landed head the base has advanced past again -- each with the
    anchor down.

    The context the roads are handed carries the workflow's two answers about
    evidence an earlier finish captured: what a reset that landed owes
    (`rewrite_landing_moved.abandons_over_the_reset`), staged on the write that
    drops the attempt, and the proof the git owners ask for before a park that
    keeps the attempt (`rewrite_landing_moved.abandons_unproved`).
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
    if observed is None:
        return True
    if observed.local_head and observed.local_head == owing.pending_pre_rebase_sha:
        return _routes_an_unmoved_head(owing, observed)
    return _routes_the_comparison(owing, observed)


def _routes_an_unmoved_head(
    context: _AutoRebaseRecoveryContext,
    observed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Route a checkout standing on the anchor, once nothing a finish of the attempt captured stands.

    Every road from here sets out to clear or reset the attempt, so the transaction an
    earlier finish captured is abandoned first, and one the abandonment could
    not retire holds the tick with the attempt standing
    (`rewrite_landing_moved.abandons_off_the_landing`).
    """
    if not _landing_moved.abandons_off_the_landing(context, observed):
        return True
    return _replay_cleanup._finish_an_unmoved_head(context, observed)


def _routes_the_comparison(
    context: _AutoRebaseRecoveryContext,
    observed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Route a recovery whose HEAD was not read on the anchor, on the record and the compare together.

    Two classifications rather than one, taken together because the answer is
    the pair. Where the REMOTE stands says which effect the dead tick got as
    far as -- still on the anchor and the push did not land, or was rolled back;
    on the rewrite and it did; anywhere else and somebody moved the branch out of
    band. What the pinned comment CARRIES says which of the transfer's own
    writes it got as far as, and both roads are handed it: the evidence a
    permit is decided on where something is left to publish, and the account a
    landed head is finished against where nothing is.

    The transaction a finish of the attempt captured is abandoned where a
    snapshot reads the landing moved, asked before anything is taken on it
    (`rewrite_landing_moved.abandons_off_the_landing`): of the checkout the fetch
    read, ahead of the remote head that completes it, and then of the remote
    head the completion read.

    The roads from there open on a write, a push, or a reset decided on the attempt,
    some of them -- the gate's, a settled transfer's report -- writing the
    tick's state whole, which would put the tick's reading back over an
    attempt or evidence record moved by no write of this recovery's. So the
    comment is asked once more whether it spells those records as the tick
    last confirmed them, and one that does not holds the tick
    (`git/base_sync/checkpoints._still_owns_the_attempt`).
    """
    if not _landing_moved.abandons_off_the_landing(context, observed):
        return True
    completed = _snapshot._complete_recovery_snapshot(context, observed)
    if completed is None:
        return True
    owned = _landing_moved.abandons_off_the_landing(context, completed) and _checkpoints._still_owns_the_attempt(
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
    where neither answers, on the counts. The exact SHAs are asked ahead of the
    counts because a replay counts as behind the commit it replaced
    (`attempts._records_the_replay`), which read alone looks like a remote
    somebody else pushed to. Where the transfer is the
    only voucher, it is the only thing the retry may publish on.

    Never over a replay `rewrite_landing_records.saw_land` says already landed:
    a remote off it is somebody's rollback, and it parks as that with nothing
    pushed over it.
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
    """Route, on the counts, a checkout that neither the recorded pair of heads nor the transfer answered for.

    Reached once the pull request is proved to be standing on neither the
    rewrite this branch carries nor the anchor the rebase pinned before git
    ran, or once nothing on the comment can say the checkout is this attempt's.
    The counts are what is left to tell those apart, and they answer the
    question they were always about: a pair of zeros over two heads that
    disagree is a reading that did not happen, a remote with commits of its own
    is one a force-push would drop, and a strictly-ahead branch is a lease this
    recovery may still try -- the push is pinned to the anchor, so a remote
    that is not on it refuses the publication rather than being overwritten.
    """
    if completed.ahead == 0 and completed.behind == 0:
        return _outcomes._reject_unknown_recovery_comparison(context, completed)
    if completed.behind > 0:
        return _outcomes._park_diverged_recovery(context, completed)
    return _rewrite_retry.retries(context, completed, carried)
