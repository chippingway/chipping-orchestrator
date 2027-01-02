# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The evidence an earlier finish of a landing made durable, proved again before a later finish routes with it.

A transaction recorded for the landed head is a captured run or carry: it goes on only as
it was recorded, and only while what it is bound to still proves (`proved_again`), and
nothing is run for that landing again. A reading that establishes movement abandons it in a
checkpoint of its own (`_abandoned`): once that lands no later route takes it, even with
everything back where it was; one nobody could take establishes none, and keeps it for a
later proof.

The recovery abandons a transaction over a landing read moving before any
finish is reached in `rewrite_landing_moved`, not through the last word here.
The protocol is in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction", its base-rewrite evidence bullets).
"""
from __future__ import annotations

import logging
from functools import partial

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    rewrite_finish_writes as _writes,
    rewrite_landing_records as _landing_records,
    verification_carries as _carries,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence
from orchestrator.workflow.engine.rewrite_evidence_proof import last_word, proves_again
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, LandedFinish

log = logging.getLogger("orchestrator.workflow")

_ADVANCED = "the base advanced past the head it was recorded for"


def recorded(finish: LandedFinish, *, logged: bool = True) -> _records.PendingEvidence | None:
    """The transaction recorded for the landed head, or None; logged where there is one, unless `logged` is False."""
    pending = _record_state.read_pending_evidence(finish.state)
    if pending is None or pending.binding.target.target_head != finish.head:
        return None
    if logged:
        log.info(
            "issue=#%d finds verification evidence revision %d an earlier finish recorded for %.8s",
            finish.issue.number, pending.revision, finish.head,
        )
    return pending


def retired(finish: LandedFinish) -> bool:
    """Whether evidence recorded for the landed head was already settled or retired; logged where so.

    A later finish then decides and runs nothing afresh. An entry pushed out of
    the evidence history is read off the attempt's receipt instead
    (`rewrite_landing_records.capture_answered`), and current evidence settled
    for the head counts the same. A history nobody can read says nothing either
    way.
    """
    about_the_head = (
        entry for entry in _settlement.read_evidence_history(finish.state) or ()
        if entry.binding.target.target_head == finish.head
    )
    entry = next(about_the_head, None)
    if entry is not None:
        log.info(
            "issue=#%d already retired verification evidence revision %d recorded for %.8s (%s); "
            "running nothing again, and the fresh reviewer owes the evidence",
            finish.issue.number, entry.revision, finish.head, entry.retired.value,
        )
        return True
    current = _settlement.read_current_evidence(finish.state)
    settled = current is not None and current.binding.target.target_head == finish.head
    if not settled and not _landing_records.capture_answered(finish.state):
        return False
    log.info(
        "issue=#%d already settled or retired the verification evidence it recorded for %.8s; "
        "deciding and running nothing again",
        finish.issue.number, finish.head,
    )
    return True


def proved_again(finish: LandedFinish, pending: _records.PendingEvidence) -> ReportEvidence:
    """The proof of `pending` again over the issue and comment read afresh, staging nothing; a refusal is logged."""
    found = proves_again(finish, pending.binding)
    if not found.proved:
        log.warning(
            "issue=#%d verification evidence revision %d recorded for %.8s does not prove again: %s",
            finish.issue.number, pending.revision, finish.head, found.refusal,
        )
    return found


def stands_before_the_route(
    finish: LandedFinish,
    *,
    landing: bool = True,
    proof: ReportEvidence | None = None,
    behind: FinishOutcome | None = None,
    whole: bool = False,
) -> FinishOutcome | None:
    """The last word on `finish`'s route, behind every request made for it so far; None to route.

    Read over the transaction still recorded for the head, beside `proof`, the
    verdict the caller already has on it (`rewrite_evidence_proof.last_word`).
    `whole` proves it again first where no `proof` was handed in, since the
    last word alone never reads the settled report again at its location, so an
    edit to it shows only to that proof. `landing` False spares reading the
    landing again, and only where no transaction is recorded.

    `behind` is where the route already stopped, and is the answer whatever
    this reads: a transaction something moved under is put to its abandonment all
    the same rather than left for a later route once the record moves back. With none
    recorded, a stop has nothing to abandon and nothing is read.

    Movement has the transaction abandoned (`_abandoned`), whatever the readings
    beside it came to. A reading nobody could take, a landing that moved, or a
    base gone elsewhere holds the route with the attempt standing, so the next
    tick classifies the branch and counts the head again.
    """
    pending = recorded(finish, logged=False)
    if pending is None and behind is not None:
        return behind
    if whole and pending is not None and proof is None:
        proof = proved_again(finish, pending)
    moved, held = last_word(
        finish,
        None if pending is None else pending.binding,
        landing=landing or pending is not None,
        earlier=proof,
    )
    stopped = None
    if pending is not None and moved is not None:
        stopped = _abandoned(finish, pending, moved.refusal)
    if stopped is None and held is not None:
        log.warning(
            "issue=#%d holding the route of %.8s behind its evidence step: %s",
            finish.issue.number, finish.head, held.refusal,
        )
        stopped = FinishOutcome.HELD
    return behind or stopped


def sets_aside(finish: LandedFinish) -> FinishOutcome | None:
    """Abandon a record made for a landed head the base advanced past; None to go on, or `_abandoned`'s hold."""
    pending = recorded(finish)
    return None if pending is None else _abandoned(finish, pending, _ADVANCED)


def _abandoned(finish: LandedFinish, pending: _records.PendingEvidence, why: str) -> FinishOutcome | None:
    """Abandon `pending` in a checkpoint of its own, or refuse it for good where that has no room; None to go on.

    HELD where that write was refused or never confirmed, and nothing is
    retried over a fresh reading: a later tick reads what stands.

    A comment with no room for the abandonment's history entry still takes a
    write that only shrinks it: the transaction is dropped with
    no entry -- an artifact the finish already posted under its receipt is
    never settled once its record is gone, and the revision floor it raised
    keeps its revision from being reused -- and the base tip the attempt
    recorded its replay as made onto (`pending_auto_base_rebase_rewrite_base`)
    is blanked with it. Every later reading of the base then proves nothing
    (`rewrite_evidence_proof.standing_refusal`, UNPROVEN), so no finish of
    this landing runs or carries the evidence again. The route is HELD behind
    that write too.
    """
    fits = _writes.abandons(finish, partial(_abandons, finish, pending=pending, why=why))
    if fits is None:
        log.warning(
            "issue=#%d holding the route of %.8s: verification evidence revision %d could not be abandoned in a "
            "checkpoint over the reading this tick last confirmed (%s)",
            finish.issue.number, finish.head, pending.revision, why,
        )
    return None if fits else FinishOutcome.HELD


def _abandons(finish: LandedFinish, staged: PinnedState, pending: _records.PendingEvidence, why: str) -> bool:
    """Stage `pending`'s abandonment into history on `staged`, or its drop where that has no room; whether it fit."""
    if _carries.abandons(staged, pending):
        log.info(
            "issue=#%d abandoning verification evidence revision %d recorded for %.8s, running nothing again: %s",
            finish.issue.number, pending.revision, finish.head, why,
        )
        return True
    log.error(
        "issue=#%d holding the route of %.8s: the pinned comment has no room to abandon "
        "verification evidence revision %d (%s); dropping it with the base tip it rests on instead",
        finish.issue.number, finish.head, pending.revision, why,
    )
    staged.set(_pinned_keys.VERIFICATION_EVIDENCE_PENDING, None)
    staged.set(_base_sync_state._PENDING_REWRITE_BASE, None)
    return False
