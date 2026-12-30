# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The evidence a landed base rewrite's head is routed with, made durable before anything announces or routes it.

`settles` lands what the evidence policy decides (`rewrite_evidence.decides`)
in one guarded commit (`rewrite_finish_writes.EVIDENCE`): the current evidence
the rewrite moved past invalidated, a fresh run or a carry recorded as the
pending transaction, or a failed run's notice. A pending transaction is made
current only by its settlement (`rewrite_finish_settlement`). A decision an
earlier finish of the landing made durable is taken up, not made again.

What each decision requires of the comment, and what holds the route instead,
is in `docs/state-machine.md#pinned-state` ("The verification-evidence
transaction", under base-rewrite evidence, made durable and recovered).
"""
from __future__ import annotations

import logging

from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.verification_evidence import VerifiedCommand
from orchestrator.workflow.engine import (
    rewrite_evidence as _rewrite_evidence,
    rewrite_finish_captured as _captured,
    rewrite_finish_failures as _failures,
    rewrite_finish_notices as _notices,
    rewrite_finish_writes as _writes,
    rewrite_landing_records as _landing_records,
    verification_record_state as _record_state,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.rewrite_evidence_models import RewriteEvidence, RewriteEvidenceRoute
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, LandedFinish
from orchestrator.workflow.engine.verification_proof import ProofReading
from orchestrator.workflow.engine.verification_records import EvidenceBinding

log = logging.getLogger("orchestrator.workflow")

# What a fresh or carried result is recorded as: the binding, the transcript,
# and the settled evidence a carry copied that transcript from.
_Licensed = tuple[EvidenceBinding, tuple[VerifiedCommand, ...], str | None]


def settles(finish: LandedFinish) -> FinishOutcome | None:
    """Decide the evidence `finish`'s landed head is routed with, and land what it requires; None to route it.

    Anything else is where the finish stops, with nothing routed and the
    attempt standing. A decision an earlier finish of this landing made
    durable is taken up with nothing run, behind the invalidation the
    current evidence is owed now: the failure notice it recorded published,
    the transaction it recorded proved again. With neither recorded, evidence
    already settled or retired for the head leaves nothing to decide, and the
    fresh reviewer owes it. Whichever of these it finds, this step ends in the
    last word (`rewrite_finish_captured.stands_before_the_route`) unless it
    stopped with no transaction recorded; one something moved under is put to
    its abandonment behind a stop too. An evidence write refused over a bound record it read moved hands
    that movement to the word as its proof (`rewrite_finish_writes._BOUND_MOVED`).
    The stop is the outcome all the same.
    """
    failure = _failures.recorded(finish.state, finish.head)
    captured = _captured.recorded(finish)
    if failure is None and captured is None and not _captured.retired(finish):
        return _decides(finish)
    staged = _writes.staging(finish)
    observed = ProofReading(finish.gh, finish.spec, finish.issue, finish.state, observed=[])
    stopped = _lands(finish, staged, observed) if _invalidates(finish, staged) else FinishOutcome.HELD
    if captured is not None:
        observed.observes(_captured.proved_again(finish, captured))
    stopped = stopped or _failures.publishes(finish, failure)
    return _captured.stands_before_the_route(
        finish, proof=next(iter(observed.observed), None), behind=stopped,
    )


def _decides(finish: LandedFinish) -> FinishOutcome | None:
    """Ask the policy, then land what its decision requires and publish a failure it found; None to route."""
    decided = _rewrite_evidence.decides(finish)
    if decided.refusal is not None and decided.refusal.holds:
        log.warning(
            "issue=#%d holding the route of %.8s: its verification evidence could not be decided (%s)",
            finish.issue.number, finish.head, decided.reason,
        )
        return FinishOutcome.HELD
    staged = _writes.staging(finish)
    if not _invalidates(finish, staged):
        return FinishOutcome.HELD
    _records(finish, decided, staged)
    notice = None
    if decided.route is RewriteEvidenceRoute.FAILED:
        notice = _notices.failure(finish, decided.run)
        _failures.records(staged, finish.head, notice)
    stopped = _lands(finish, staged) or _failures.publishes(finish, notice)
    return stopped or _captured.stands_before_the_route(finish, landing=decided.run is not None)


def _invalidates(finish: LandedFinish, staged: PinnedState) -> bool:
    """Stage the invalidation the current evidence is owed now on `staged`; False only where it has no room.

    Owed is asked here, behind any commands the decision ran, rather than taken
    from the decision, whose answer was read before them
    (`rewrite_evidence.invalidates_current`).
    """
    if not _rewrite_evidence.invalidates_current(finish) or _settlement.retire_current_evidence(staged):
        return True
    log.error(
        "issue=#%d holding the route of %.8s: the pinned comment has no room to invalidate "
        "the verification evidence its base rewrite moved past",
        finish.issue.number, finish.head,
    )
    return False


def _records(finish: LandedFinish, decided: RewriteEvidence, staged: PinnedState) -> None:
    """Stage the transaction a fresh or carried result is recorded as, where the comment can take it.

    Staged with the attempt's receipt of it, which says, before any mark is
    down, that the transaction is this finish's own. One the comment cannot
    take leaves `staged` as it was, and the fresh reviewer owes the
    evidence.
    """
    licensed = _licensed(decided)
    if licensed is None:
        return
    binding, commands, copied_from = licensed
    pending = _record_state.mint_pending_evidence(staged, finish.issue.number, binding, commands, copied_from)
    if pending is not None and _landing_records.records(staged, pending):
        log.info(
            "issue=#%d recorded %s verification evidence revision %d for %.8s ahead of its route",
            finish.issue.number, decided.route.value, pending.revision, finish.head,
        )
        return
    log.error(
        "issue=#%d could not record the %s verification evidence of %.8s on its pinned comment; "
        "the fresh reviewer owes it",
        finish.issue.number, decided.route.value, finish.head,
    )


def _licensed(decided: RewriteEvidence) -> _Licensed | None:
    """What `decided` licenses recording, or None for a decision that records no evidence."""
    if decided.fresh is not None:
        binding, commands = decided.fresh
        return binding, commands, None
    carry = decided.carry
    if carry is None:
        return None
    return carry.binding, carry.commands, carry.copied_from


def _lands(
    finish: LandedFinish, staged: PinnedState, observed: ProofReading | None = None,
) -> FinishOutcome | None:
    """Land what `staged` carries over the fresh comment; None where it landed or there was nothing to write.

    `observed` collects the movement a refusal read (`rewrite_finish_writes.lands`).
    """
    if staged.state_data == finish.state.state_data:
        return None
    return _writes.lands(finish, staged, _writes.EVIDENCE, observed)
