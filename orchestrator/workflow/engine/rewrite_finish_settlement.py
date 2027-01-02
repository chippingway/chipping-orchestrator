# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The evidence a landed base rewrite's finish resolves, published and settled under its anchor before it announces.

The finish answers the transaction its evidence step recorded (`settles`)
through the reconciliation's own answer (`verification_transaction.answers`),
with no artifact protocol of its own, while the dispatcher's reconciliation
stands aside behind the standing anchor. What it adds is that anchor: the
landing is read over again behind the proof's other readings (`_anchored`), and
the answer's writes are decided on the attempt as the finish read it. A
comment the answer leaves carrying another attempt or another pending record
holds the route with that record kept (`_answered_alone`).

Everything the proof reads again, what each answer does to the route, and the
settlement this step cannot tell from its own are in
`docs/state-machine.md#pinned-state` ("The verification-evidence transaction",
under base-rewrite evidence, settled under the anchor and recovered) and
`docs/state-machine.md#base-refresh` ("The base-rewrite finalization
contract").
"""
from __future__ import annotations

import logging
from functools import partial

from orchestrator.workflow.auto_rebase import attempts as _attempts
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    rewrite_finish_captured as _captured,
    rewrite_finish_evidence as _evidence,
    verification_proof as _proof,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
    verification_transaction as _transaction,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence
from orchestrator.workflow.engine.rewrite_evidence import invalidates_current
from orchestrator.workflow.engine.rewrite_evidence_proof import MOVEMENT, _reads_again, last_word
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, LandedFinish
from orchestrator.workflow.engine.rewrite_landing_records import capture_answered, out_of_step, resolved

log = logging.getLogger("orchestrator.workflow")


def resolves(finish: LandedFinish) -> FinishOutcome | None:
    """Resolve the evidence `finish`'s landed head is routed with, before anything announces it; None to go on.

    A head the base advanced past again is not routed: a transaction an earlier
    finish recorded for it is abandoned (`rewrite_finish_captured.sets_aside`),
    and evidence an earlier finish settled for it is kept for the rebase behind
    it. For any other head, evidence already settled for it is taken with
    nothing decided, run, posted, or settled again, but only where no
    transaction for the head stands beside it -- a newer one supersedes it once
    settled -- and the configuration it was taken under is still in place.
    Otherwise the evidence step decides (`rewrite_finish_evidence.settles`) and
    what it recorded is published and settled here (`settles`).

    A record out of step with evidence already resolved for the landing holds
    ahead of all of that (`_holds_out_of_step`), since nobody can say what was
    owed. It holds a continuation too, since announcing
    it, resetting the round, and retiring the attempt would leave the record
    owed behind a cleared attempt.
    """
    held = _holds_out_of_step(finish)
    if held is not None:
        return held
    if finish.behind:
        return _captured.sets_aside(finish)
    current = _settlement.read_current_evidence(finish.state)
    standing = current is not None and current.binding.target.target_head == finish.head and (
        _captured.recorded(finish, logged=False) is None
    )
    if not standing or invalidates_current(finish):
        return _evidence.settles(finish) or settles(finish)
    log.info(
        "issue=#%d already settled verification evidence revision %d for %.8s; settling and running nothing again",
        finish.issue.number, current.revision, finish.head,
    )
    return _captured.stands_before_the_route(finish)


def settles(finish: LandedFinish) -> FinishOutcome | None:
    """Publish and settle the transaction recorded for the landed head under the standing anchor; None to route.

    None too where nothing is recorded for the head, since the evidence is then
    the fresh reviewer's. HELD where the issue or its pinned comment would not
    read again, or where the comment the answer left carries another attempt or
    pending record (`_answered_alone`): that is asked before anything proves,
    abandons, announces, or clears over it, so the record stands exactly as it
    reads. Otherwise the route goes on as `_behind_the_answer` says, over the
    movement the answer itself read, put back since or not.
    """
    pending = _captured.recorded(finish, logged=False)
    if pending is None:
        return None
    attempt = _commit_models.PinnedCommit.capture(finish.state, prerequisites=_attempts._ATTEMPT_KEYS)
    read = _reads_again(finish)
    proof = _proof.ProofReading(
        finish.gh,
        finish.spec,
        finish.issue if read is None else read[0],
        finish.state,
        anchored=partial(_anchored, finish), rests_on=tuple(_attempts._ATTEMPT_KEYS), observed=[],
    )
    if read is not None:
        _transaction.answers(proof, pending)
    if read is None or not _answered_alone(finish, pending, attempt):
        log.warning(
            "issue=#%d holding the route of %.8s: the issue would not read again, or another attempt or "
            "evidence record stands where verification evidence revision %d was answered",
            finish.issue.number, finish.head, pending.revision,
        )
        return FinishOutcome.HELD
    movements = [refused for refused in proof.observed if not refused.holds or refused in MOVEMENT]
    return _behind_the_answer(finish, pending, movements)


def _behind_the_answer(
    finish: LandedFinish, pending: _records.PendingEvidence, movements: list[ReportEvidence],
) -> FinishOutcome | None:
    """Where the route goes once `pending` was answered, over the movement the answer read; None to route.

    `movements` is what the answer read, sorted as the last word sorts its
    own readings (`rewrite_evidence_proof.MOVEMENT`). A transaction settled
    or retired by the answer is resolved afresh (`resolves`), so the records it left
    are held to agree before anything is announced. One still owed goes to the last
    word over the first such movement, or over its proof taken again: a hold of that
    word's is the answer, and otherwise it is resolved afresh where the word abandoned
    it, and HELD while it stands.
    """
    if _captured.recorded(finish, logged=False) is None:
        return resolves(finish)
    proof = movements[0] if movements else _captured.proved_again(finish, pending)
    stopped = _captured.stands_before_the_route(finish, proof=proof)
    if stopped is not None or _captured.recorded(finish, logged=False) is None:
        return stopped or resolves(finish)
    log.warning(
        "issue=#%d holding the route of %.8s: verification evidence revision %d is still owed to its pull request",
        finish.issue.number, finish.head, pending.revision,
    )
    return FinishOutcome.HELD


def _anchored(finish: LandedFinish) -> ReportEvidence | None:
    """The anchor's own proof of the landed head, asked behind every other reading of a proof under it; or None.

    The landing read over again with no binding (`rewrite_evidence_proof.last_word`):
    the remote branch, the base the replay was made onto, the checkout, and the
    local base ref it counts against -- so a head pushed or a base advanced
    while the publication's or the settlement's requests were answered refuses
    them. Movement first, then a reading nobody could take.
    """
    moved, held = last_word(finish)
    return moved or held


def _answered_alone(
    finish: LandedFinish, pending: _records.PendingEvidence, attempt: _commit_models.PinnedCommit,
) -> bool:
    """Whether the comment the answer left is `pending`'s alone: owed still, or settled or retired with nothing beside.

    Any other pending record, one nobody can read, or `pending` gone with no
    trace of its settlement or retirement counts as a record no write of this
    finish's made, which it may neither prove `pending`'s refusals over nor
    route past; and so is an attempt other than `attempt`, the one the finish
    captured before the answer.
    """
    state = finish.state
    if attempt.moved(state.state_data):
        return False
    if _record_state.carries_pending_evidence(state):
        return _record_state.read_pending_evidence(state) == pending
    current = _settlement.read_current_evidence(state)
    receipts = {entry.receipt for entry in _settlement.read_evidence_history(state) or ()}
    if current is not None:
        receipts.add(current.receipt)
    return pending.receipt in receipts


def _holds_out_of_step(finish: LandedFinish) -> FinishOutcome | None:
    """HELD, logged, where another record stands beside evidence an earlier finish of this landing resolved; or None.

    The current evidence counts only where it answers for the landed head under
    the context configured now, and never for a continuation, which routes
    none: evidence the configuration moved past is the evidence step's to
    invalidate (`rewrite_evidence.invalidates_current`), not a last word the
    route is held over, which would hold it for good. None where nothing was
    settled or retired for the head yet -- by the records
    (`rewrite_landing_records.resolved`), or, once the history no longer
    keeps the run, by the receipt the finish put on the attempt
    (`rewrite_landing_records.capture_answered`) -- and where a transaction is
    recorded for the head, which the finish answers itself. Otherwise any
    record out of step beside that evidence holds
    (`rewrite_landing_records.out_of_step`).
    """
    current = _settlement.read_current_evidence(finish.state)
    if current is not None and current.binding.target.target_head != finish.head:
        current = None
    if finish.behind or invalidates_current(finish):
        current = None
    settled = resolved(finish.state, finish.head) or capture_answered(finish.state)
    beside = ""
    if settled and _captured.recorded(finish, logged=False) is None:
        beside = out_of_step(finish.state, current)
    if not beside:
        return None
    log.warning(
        "issue=#%d holding the route of %.8s: the verification evidence already resolved for it is out of step: %s",
        finish.issue.number, finish.head, beside,
    )
    return FinishOutcome.HELD
