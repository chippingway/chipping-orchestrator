# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Settle a published verification artifact in the one guarded commit that makes it current.

The settlement proves the whole binding once more before it declares anything
current, because a post is long enough for any of it to move, and commits over
the pinned comment as last read.

The order the readings are taken in, what the commit owns, and what each
refusal leaves are in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction").
"""
from __future__ import annotations

import logging
from typing import Any

from github.Issue import Issue

from orchestrator.github import labels as _labels, pull_request_reports as _pr_reports
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    pinned_adoption as _adoption,
    pinned_commit as _commit,
    verification_comments as _verification_comments,
    verification_durable as _durable,
    verification_proof as _proof,
    verification_records as _records,
    verification_unguarded as _unguarded,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.verification_carries import ABANDONS, abandons, abandons_on_refusal
from orchestrator.workflow.engine.verification_current import copied_source_verdict
from orchestrator.workflow.engine.verification_settlement_state import settled_state
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What a settlement may write: this domain's four records, the revision floor
# beside them -- left as the transaction's own record raised it, and held to
# that as a bound record -- and the ledger entry its artifact takes. The
# publication prepares the same commit ahead of the post.
SETTLES = (*_records.EVIDENCE_RECORDS, *_verification_comments.MERGED_LEDGER)

# What abandoning a transaction whose binding was refused may write: the
# abandonment's own fields, and the ledger entry its artifact takes.
ABANDONS_RECORDING = (*ABANDONS, *_verification_comments.MERGED_LEDGER)


def settles(
    reading: _proof.ProofReading,
    pending: _records.PendingEvidence,
    comment_id: int,
) -> bool:
    """Declare one published transaction current in one guarded commit, or leave it owed or abandoned; True holds.

    Composed over the pinned comment as it stands behind the whole proof
    rather than the state in hand, and committed only over a comment still
    carrying every bound record as that reading did. Nothing is written where
    the issue or the comment will not read again, or the issue reads again as
    no longer live work.
    """
    fresh = _unguarded.live_issue(reading)
    if isinstance(fresh, ReportEvidence):
        latest, refused = None, fresh
    else:
        latest, refused = _proof_refusal(reading, fresh, pending, comment_id)
        if refused is None:
            return _commits(reading, latest, _label_of(fresh), pending, comment_id)
    log.info(
        "issue=#%d is not settling verification evidence revision %d: %s; "
        "leaving it owed", reading.issue.number, pending.revision, refused.refusal,
    )
    if latest is None:
        return refused.holds
    return _leaves_it_owed(reading, latest, pending, comment_id, refused)


def _proof_refusal(
    reading: _proof.ProofReading,
    fresh: Issue,
    pending: _records.PendingEvidence,
    comment_id: int,
) -> tuple[PinnedState | None, ReportEvidence | None]:
    """The pinned comment as last read, and the refusal the binding earns over it.

    The comment has to carry every bound record as the state in hand does, and
    once more, behind the whole proof taken over it, as that proof read them:
    the proof's requests are long enough for somebody to edit one of them -- the
    approval record a carried binding answers
    through among them. The last reading is the one the
    settlement is composed over and guarded by, and the one an abandonment is
    staged on; None where it or the issue read last will not read, and where
    that issue is no longer live work, which leaves nothing written.
    """
    durable, refused = _durable.durable_comment(reading.gh, fresh, reading.state, reading.rests_on)
    reading.observes(refused)
    if refused is not None:
        return durable, refused
    proved = _proof.binding_verdict(
        _proof.ProofReading(reading.gh, reading.spec, fresh, durable, reading.anchored, reading.rests_on),
        pending.binding,
        lambda pull_request: _artifact_refusal(reading, pending, pull_request, comment_id),
    )
    refused = None if proved.proved else proved
    reading.observes(refused)
    durable, moved = _durable.durable_comment(reading.gh, fresh, durable, reading.rests_on)
    reading.observes(moved)
    if moved is not None or refused is not None:
        return durable, moved or refused
    return _behind_the_proof(reading, durable, pending, proved.pull_request, comment_id)


def _behind_the_proof(
    reading: _proof.ProofReading,
    durable: PinnedState,
    pending: _records.PendingEvidence,
    pull_request: Any,
    comment_id: int,
) -> tuple[PinnedState | None, ReportEvidence | None]:
    """What the readings behind the whole proof and the comment's re-read refuse, over `durable`; or None.

    The artifact is read once more first (`_artifact_refusal`), then the
    readings no guarded commit holds (`verification_unguarded`). The comment
    is None where the issue read last would not read or is no longer live
    work, which leaves nothing written.
    """
    edited = _artifact_refusal(reading, pending, pull_request, comment_id)
    reading.observes(edited)
    if edited is not None:
        return durable, edited
    behind, refused = _unguarded.unguarded_refusal(reading, durable, pending)
    return (None if behind is None else durable), refused


def _artifact_refusal(
    reading: _proof.ProofReading,
    pending: _records.PendingEvidence,
    pull_request: Any,
    comment_id: int,
) -> ReportEvidence | None:
    """Refuse an artifact that is no longer exactly this transaction's at `comment_id`, or None.

    A thread nobody could read holds; an artifact gone, edited, or any other
    defers, for the next publication of a transaction left owed to look for
    it by its receipt again, and post it where it is gone. Behind it,
    the source a carry copied its transcript from is read again on the same
    pull request (`verification_current.copied_source_verdict`).
    """
    presence, found = reading.gh.reread_verification_artifact(pull_request, comment_id)
    if presence is _pr_reports.ReportPresence.UNCONFIRMED:
        return ReportEvidence(
            ReportEvidenceVerdict.HOLD,
            "the published artifact could not be re-read before the settlement",
        )
    if presence is _pr_reports.ReportPresence.PRESENT and found == pending.artifact:
        return copied_source_verdict(reading.gh, reading.state, pending, pull_request)
    return ReportEvidence(
        ReportEvidenceVerdict.DEFER,
        "the published artifact is gone or no longer the one this transaction posted",
    )


def _commits(
    reading: _proof.ProofReading,
    latest: PinnedState,
    label: WorkflowLabel | None,
    pending: _records.PendingEvidence,
    comment_id: int,
) -> bool:
    """Make `pending` current in one guarded commit composed over `latest`; True where the tick holds.

    Where it lands, a copy of the reading it landed as becomes the state in
    hand (`pinned_adoption.adopts`). Where it is refused nothing is abandoned,
    a carry included, since nothing refused its binding; only where that refusal
    does not hold the tick is the artifact's ledger entry attempted in a commit
    of its own (`verification_comments.records_the_artifact`). Which refusals
    hold it is `verification_durable.refusal_of`'s to say, and a settlement this
    build will not store holds it too.
    """
    composed = settled_state(latest, pending, comment_id, label)
    if composed is None:
        log.error(
            "issue=#%d published verification evidence revision %d and settles "
            "into a record this build will not store; holding the tick",
            reading.issue.number, pending.revision,
        )
        return True
    _comments._track_orchestrator_comment(composed, comment_id)
    outcome = _commit.commit(
        reading.gh, reading.issue, _durable.guarded(latest, SETTLES, reading.rests_on), composed.state_data,
        _verification_comments.MERGED_LEDGER,
    )
    refused = _durable.refusal_of(outcome)
    if refused is None:
        _adoption.adopts(reading.state, outcome.reading)
        log.info(
            "issue=#%d settled verification evidence revision %d on PR #%d",
            reading.issue.number, pending.revision,
            pending.binding.target.publication.pr_number,
        )
        return False
    log.error(
        "issue=#%d published verification evidence revision %d and did not "
        "settle it: %s; leaving it owed", reading.issue.number, pending.revision,
        refused.refusal,
    )
    if refused.holds:
        return True
    if outcome.fields:
        reading.observes(refused)
    return _verification_comments.records_the_artifact(reading.gh, reading.issue, reading.state, comment_id)


def _leaves_it_owed(
    reading: _proof.ProofReading,
    latest: PinnedState,
    pending: _records.PendingEvidence,
    comment_id: int,
    refused: ReportEvidence,
) -> bool:
    """Leave on the comment what a refused binding owes it, the artifact's entry or an abandonment; True holds.

    The artifact was posted whatever was refused, so its ledger entry
    is attempted over the comment as it stands, and what came of that is
    `verification_comments.records_the_artifact`'s to say. For a transaction
    `verification_carries.abandons_on_refusal` names, what
    `verification_carries.abandons` stages is committed instead, that ledger
    entry with it, in one guarded commit over `latest`; whether the transaction
    left with it is that function's to say. Only where the refusal does
    not hold and `latest` still carries every bound record as the tick read it,
    though; otherwise nothing is abandoned and the ledger entry is
    attempted alone. An abandonment refused without holding falls back to that
    attempt too; one that holds ends here.
    """
    moved = _durable.guarded(reading.state, (), reading.rests_on).moved(latest.state_data)
    if refused.holds or moved or not abandons_on_refusal(pending, anchored=reading.anchored is not None):
        held = _verification_comments.records_the_artifact(reading.gh, reading.issue, reading.state, comment_id)
        return held or refused.holds
    guard = _durable.guarded(latest, ABANDONS_RECORDING, reading.rests_on)
    _comments._track_orchestrator_comment(latest, comment_id)
    abandons(latest, pending)
    outcome = _commit.commit(
        reading.gh, reading.issue, guard, latest.state_data, _verification_comments.MERGED_LEDGER,
    )
    abandoned = _durable.refusal_of(outcome)
    if abandoned is None:
        _adoption.adopts(reading.state, outcome.reading)
        return False
    log.info(
        "issue=#%d is not abandoning the refused carry of verification evidence "
        "revision %d: %s; leaving it owed", reading.issue.number, pending.revision,
        abandoned.refusal,
    )
    if abandoned.holds:
        return True
    return _verification_comments.records_the_artifact(reading.gh, reading.issue, reading.state, comment_id)


def _label_of(fresh: Issue) -> WorkflowLabel | None:
    """The workflow label `fresh` carries, which the settlement is recorded under, or None where it will not read.

    Never raised out of: a settlement raising out of a lazy label read would
    leave the artifact published and the transaction still owed.
    """
    try:
        return _labels.workflow_label(fresh)
    except Exception:
        log.exception(
            "issue=#%d could not read the label its verification evidence "
            "settled under; recording the settlement without one", fresh.number,
        )
        return None
