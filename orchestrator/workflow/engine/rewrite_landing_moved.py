# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The evidence a landed rewrite's finish captured, abandoned wherever its recovery reads the landing moved.

A finish that recorded the landed head's evidence transaction and stopped
before it settled or abandoned it leaves it pending beside the attempt. A recovery road that
clears, resets, or parks the attempt without finishing it would leave the transaction for a
later route, or for the dispatcher's reconciliation once the attempt is cleared, to take
over a landing that moved. These helpers are what such a road asks first, or stages on its
own park's write (`abandons_over_the_reset`).

Only a transaction a finish of the attempt recorded is read
(`rewrite_landing_records.captured`): any other pending one, and evidence a
finish already settled for the head, is none of these helpers' to retire. Which
road asks which helper is in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator.git.base_sync import (
    checkpoints as _checkpoints,
    state as _base_sync_state,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.rewrite_handoffs import _LandedRewrite, _PushOutcome
from orchestrator.git.ref_transport import _RefRead
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import (
    recovery_push as _recovery_push,
    replay_evidence as _replay_evidence,
)
from orchestrator.workflow.engine import (
    report_commits as _commits,
    rewrite_evidence_proof as _evidence_proof,
    rewrite_finish_captured as _captured,
    rewrite_landing_records as _landing_records,
    verification_carries as _carries,
)
from orchestrator.workflow.engine.rewrite_finish_models import FinishRoad, LandedFinish

log = logging.getLogger("orchestrator.workflow")

_RELEASED = "in the write that releases its attempt behind the reset that took the checkout off it"

_CHECKOUT_GONE = "in the write that parks its attempt, the checkout it was captured on gone"


def abandons_over_the_reset(context: _AutoRebaseContext | _AutoRebaseRecoveryContext, why: str = _RELEASED) -> None:
    """Stage the abandonment of what a finish captured for the landed head on `context`'s state.

    A reset that landed took the checkout off that head, which is movement under the
    transaction. Staged on the state whose changes the reset's park then lands, the
    abandonment goes with the attempt's release or not at all, so no cleared attempt
    leaves the transaction behind it for the reconciliation to settle once the checkout
    is put back. With no room for its history entry, the transaction is dropped and the
    recorded base tip blanked with it, refused for good as the finish's own abandonment
    refuses one (`rewrite_finish_captured._abandoned`): the attempt can outlive that
    write, as the park over a checkout gone from disk keeps it. `why` names the write it
    rides or the movement it answers, logged.
    """
    pending = _landing_records.captured(context.state)
    if pending is None:
        return
    head = pending.binding.target.target_head
    log.info(
        "issue=#%d abandoning verification evidence revision %d recorded for %.8s, %s",
        context.issue.number, pending.revision, head, why,
    )
    if not _carries.abandons(context.state, pending):
        context.state.set(_pinned_keys.VERIFICATION_EVIDENCE_PENDING, None)
        context.state.set(_base_sync_state._PENDING_REWRITE_BASE, None)


def abandons_off_the_landing(context: _AutoRebaseRecoveryContext, snapshot: _AutoRebaseRecoverySnapshot) -> bool:
    """Abandon the transaction a finish captured for the landed head where `snapshot` reads a head off it; may it go on.

    A head the snapshot holds as "" is one nobody read, which
    establishes no movement, so the transaction is kept for a reset that
    lands to abandon (`abandons_over_the_reset`). False only where the
    abandonment is not known to have landed (`abandons`), logged.
    """
    pending = _landing_records.captured(context.state)
    head = "" if pending is None else pending.binding.target.target_head
    if not head or not {snapshot.local_head, snapshot.remote_head} - {"", head}:
        return True
    if abandons(context):
        return True
    log.warning(
        "issue=#%d holding the recovery of %.8s: the verification evidence captured for it could not be "
        "abandoned yet, so nothing is reset, cleared, or parked until a later tick abandons it",
        context.issue.number, head,
    )
    return False


def abandons(context: _AutoRebaseRecoveryContext, why: str = _evidence_proof.LEFT_THE_LANDING.refusal) -> bool:
    """Abandon what a finish of the attempt captured, over movement already read; whether it is known to be gone.

    `why` is that movement, logged. The abandonment is staged on a copy of the
    tick's state (`abandons_over_the_reset`) and landed as the attempt's checkpoint
    (`git/base_sync/checkpoints._lands_the_checkpoint`). Nothing is read again for
    the movement and nothing is routed, and nothing is written where no such
    transaction is recorded, which answers True. False where that write was refused,
    with nothing written, or never confirmed, when it may have landed.
    """
    if _landing_records.captured(context.state) is None:
        return True
    staged = _commits.ReportCommit(context.gh, context.issue, context.state).staging()
    abandons_over_the_reset(replace(context, state=staged), why)
    return _checkpoints._lands_the_checkpoint(
        context.gh, context.issue, context.state, "abandoning the evidence captured for the landing", staged,
    )


def abandons_unproved(context: _AutoRebaseRecoveryContext) -> bool:
    """Prove the transaction a finish captured for the landed head before a park keeps it, abandoning it where it moved.

    Whether the park may go on, over the checkout as it reads now and the branch the
    comment names (`proves_captured`). Nothing is read or written where no such
    transaction stands, and one nothing moved under is kept. With no checkout on
    disk there is nothing to prove the landing over, the checkout it was captured on
    being gone, so the abandonment is staged on `context`'s state for the write the
    caller makes next (`abandons_over_the_reset`). False only where movement was read and the
    abandonment is not known to have landed (`abandons`) -- and where the comment
    names no branch live work may use (`naming._admitted_branch`), since no landing
    can be proved over a branch nothing may be pushed to, and nothing derived stands
    in for it.
    """
    if _landing_records.captured(context.state) is None:
        return True
    if not context.worktree.is_dir():
        abandons_over_the_reset(context, _CHECKOUT_GONE)
        return True
    branch = _naming._admitted_branch(context.state, context.spec, context.issue.number)
    if branch is None:
        log.warning(
            "issue=#%d records no branch live work may use; holding its "
            "captured landing unproved with nothing parked", context.issue.number,
        )
        return False
    return proves_captured(context, _AutoRebaseRecoverySnapshot(branch=branch, local_head=""))


def proves_captured(context: _AutoRebaseRecoveryContext, snapshot: _AutoRebaseRecoverySnapshot) -> bool:
    """Prove the transaction a finish captured for the landed head, abandoning it where it moved; may a park go on.

    Over the landing as `snapshot` read it, a checkout with no head read
    among it. The transaction's binding is proved again over the issue and
    comment read afresh (`rewrite_finish_captured.proved_again`) and held to
    the last word beside it (`rewrite_evidence_proof.last_word`), neither of
    which rests on the recovery's own fetch, which may be what failed. One that still proves,
    or that only a reading nobody could take holds, is kept and answers True; where either
    reads movement, it is abandoned over that movement (`abandons`), and False is that
    abandonment not known to have landed.
    """
    pending = _landing_records.captured(context.state)
    if pending is None:
        return True
    finish = _finish(context, pending.binding.target.target_head, snapshot)
    proof = _captured.proved_again(finish, pending)
    moved = _evidence_proof.last_word(finish, pending.binding, earlier=proof)[0]
    return moved is None or abandons(context, moved.refusal)


def _finish(context: _AutoRebaseRecoveryContext, head: str, snapshot: _AutoRebaseRecoverySnapshot) -> LandedFinish:
    """The finish of `head`'s landing as `snapshot` read it, over the checkout read now."""
    read = _recovery_push._recovered_candidate(context, snapshot)
    return LandedFinish(
        gh=context.gh,
        spec=context.spec,
        issue=context.issue,
        state=context.state,
        landed=_LandedRewrite(
            candidate=replace(read, checkout=replace(read.checkout, head=head)),
            outcome=_PushOutcome.OBSERVED,
            remote=_RefRead(sha=snapshot.remote_head),
        ),
        label=_replay_evidence._recovered_stage(context.label),
        road=FinishRoad.RECOVERY,
    )
