# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Verification evidence this issue recorded and has not yet made current.

Reconciles a recorded transaction: proves what it
is bound to, has its artifact posted and the record settled
(`verification_publishing`), or puts it to retirement, holds the tick, or
leaves it owed.
It never completes on an absence.

Unlike the report transaction it never parks. Evidence is reproducible, since
a fresh reviewer can run the commands again, so a record nobody can read is
put to retirement rather than in front of a human.

Where the guard sits, what it stands aside for, and which answer retires,
holds, or leaves a transaction owed are in `docs/state-machine.md#pinned-state`
("The verification-evidence transaction").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    report_publication_evidence as _publication,
    verification_current as _current,
    verification_durable as _durable,
    verification_live_work as _live_work,
    verification_proof as _proof,
    verification_publishing as _publishing,
    verification_record_state as _record_state,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence
from orchestrator.workflow.engine.verification_carries import abandons_afresh, abandons_on_refusal
from orchestrator.workflow.engine.verification_records import PendingEvidence

log = logging.getLogger("orchestrator.workflow")


def _reconciles_pending_evidence(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state: PinnedState,
) -> bool:
    """Finish an evidence transaction this issue recorded and never completed.

    True holds the tick, as a transaction owed under a standing auto-rebase
    anchor always does. False is every other tick: nothing owed, work that is
    not live, a transaction settled, retired, or still owed behind a refusal.

    The anchor is asked here as well as ahead of this guard: a transaction a
    landed rewrite's finish recorded is that finish's -- or the recovery's that
    completes it -- to settle, route, or abandon while the attempt stands, and
    settled here behind its back it would outlive a movement the recovery read
    but could not yet record.
    """
    if not _record_state.carries_pending_evidence(state):
        return False
    if state.get(_base_sync_state._PENDING_PUSH_SHA):
        log.info(
            "issue=#%d leaves the verification evidence it owes to the recovery of its standing base rewrite",
            issue.number,
        )
        return True
    if _live_work.stands_aside(issue, label):
        log.info(
            "issue=#%d is not live work (label=%r); leaving the verification "
            "evidence it owes where it stands", issue.number, label,
        )
        return False
    reading = _proof.ProofReading(gh, spec, issue, state)
    pending = _record_state.read_pending_evidence(state)
    if pending is None:
        log.error(
            "issue=#%d records verification evidence this build cannot read; "
            "dropping it, since evidence nobody can read is evidence nobody has",
            issue.number,
        )
        return _retires(reading, None)
    return answers(reading, pending)


def answers(reading: _proof.ProofReading, pending: PendingEvidence) -> bool:
    """Answer one readable transaction: replayed, outdated, ended, unproved, or published; True holds the tick.

    The two pinned questions come first, since they cost nothing and neither
    depends on the pull request. Then the publication, ahead of the rest of
    the proof (`verification_proof`): an ENDED pull request puts the
    transaction to retirement, and what that comes to is
    `verification_carries.abandons_afresh`'s. The source a carry copied is read
    last, on the pull request the proof read.

    The reading a confirmed write landed as becomes `reading.state`.
    """
    gh, issue, state = reading.gh, reading.issue, reading.state
    if _already_recorded(state, pending):
        log.info(
            "issue=#%d already settled or retired verification evidence "
            "revision %d; dropping the record rather than repeating it",
            issue.number, pending.revision,
        )
        return _retires(reading, pending, indexed=True)
    # Settling a record another revision outranks would put an older run over
    # an artifact that may already be newer.
    if _current.outranked(state, pending.revision):
        log.info(
            "issue=#%d recorded verification evidence past revision %d, or "
            "cannot say what it spent; abandoning it", issue.number, pending.revision,
        )
        return _retires(reading, pending)
    found = _publication.subject_verdict(gh, pending.binding.target.publication)
    if found.ended:
        log.info(
            "issue=#%d owes verification evidence to a pull request that is "
            "over; abandoning revision %d", issue.number, pending.revision,
        )
        return _retires(reading, pending)
    evidence = _proof.rest_verdict(reading, pending.binding, found)
    if evidence.proved:
        evidence = _current.copied_source_verdict(gh, state, pending, evidence.pull_request) or evidence
    if not evidence.proved:
        return _stands_down(reading, pending, evidence)
    return _publishing.publishes(reading, pending, evidence.pull_request)


def _stands_down(
    reading: _proof.ProofReading,
    pending: PendingEvidence,
    evidence: ReportEvidence,
) -> bool:
    """Answer a proof short of PROVED: an unread reading holds, and the transaction is put to abandonment or left owed.

    True where the tick is held. Which transactions a refusal puts to
    abandonment is `verification_carries.abandons_on_refusal`'s rule.
    """
    log.info(
        "issue=#%d cannot make verification evidence revision %d current "
        "yet: %s", reading.issue.number, pending.revision, evidence.refusal,
    )
    reading.observes(evidence)
    anchored = reading.anchored is not None
    if evidence.holds or not abandons_on_refusal(pending, anchored=anchored):
        return evidence.holds
    return _retires(reading, pending)


def _already_recorded(state: PinnedState, pending: PendingEvidence) -> bool:
    """Whether a settled or retired record already carries this transaction's revision."""
    recorded = (
        _settlement.read_current_evidence(state),
        _settlement.read_evidence_handoff(state),
        *(_settlement.read_evidence_history(state) or ()),
    )
    return any(
        record is not None and record.revision == pending.revision
        for record in recorded
    )


def _retires(
    reading: _proof.ProofReading,
    pending: PendingEvidence | None,
    *,
    indexed: bool = False,
) -> bool:
    """Attempt a transaction's retirement in one guarded commit over the comment as it stands; True holds.

    `indexed` drops the record outright, for a revision a settled or retired
    record already carries, owning that record alone. Otherwise abandoning or
    dropping it is `verification_carries.abandons_afresh`'s. Either way what
    holds the tick is `verification_durable.durable_comment`'s and
    `refusal_of`'s to say, and a retirement refused without holding it leaves
    the record as it is.
    """
    gh, issue = reading.gh, reading.issue
    if not indexed:
        return abandons_afresh(reading, pending)
    durable, refused = _durable.durable_comment(gh, issue, reading.state, reading.rests_on)
    if refused is None:
        guard = _durable.guarded(durable, (_pinned_keys.VERIFICATION_EVIDENCE_PENDING,), reading.rests_on)
        durable.set(_pinned_keys.VERIFICATION_EVIDENCE_PENDING, None)
        refused = _durable.lands(gh, issue, reading.state, guard, durable)
    if refused is None:
        return False
    log.info(
        "issue=#%d is not dropping the verification evidence record it already "
        "settled or retired: %s", issue.number, refused.refusal,
    )
    return refused.holds
