# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Post a proved transaction's artifact, and settle it in the one commit that makes it current.

The post is scoped by the transaction's receipt, so a retry looks for its own
artifact; what it can find, and which reading licenses a post, are
`github/pull_request_reports`'s. Only a reading that says the artifact is
PRESENT settles anything. The id of the comment it landed as is offered to the
ledger on the way, where it reads (`verification_comments`).

What is asked ahead of the post, and what each reading short of PRESENT leaves,
are in `docs/state-machine.md#pinned-state` ("The verification-evidence
transaction").
"""
from __future__ import annotations

import logging
from typing import Any

from orchestrator.github import pull_request_reports as _pr_reports, verification_evidence as _evidence
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    pinned_commit as _commit,
    verification_comments as _verification_comments,
    verification_durable as _durable,
    verification_proof as _proof,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
    verification_settling as _settling,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidence, ReportEvidenceVerdict
from orchestrator.workflow.engine.verification_carries import abandons_afresh, abandons_on_refusal
from orchestrator.workflow.engine.verification_unguarded import unguarded_refusal

log = logging.getLogger("orchestrator.workflow")

_EDITED = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "our comment under this transaction's receipt no longer reads as its artifact",
)

_NO_ROOM = ReportEvidence(
    ReportEvidenceVerdict.DEFER,
    "the pinned comment has no room to settle the evidence and later invalidate it",
)


def publishes(
    reading: _proof.ProofReading,
    pending: _records.PendingEvidence,
    pull_request: Any,
) -> bool:
    """Post `pending`'s artifact onto the proved pull request and settle it if it lands.

    True holds the tick; False lets it carry on, over a transaction settled,
    abandoned, or still owed.
    """
    issue = reading.issue
    held = _stops_before_the_post(reading, pending)
    if held is not None:
        return held
    try:
        lookup = _verification_comments._publish_verification_artifact(
            reading.gh, pull_request, reading.state, pending.artifact,
        )
    except _evidence.ArtifactRefusedError:
        log.exception(
            "issue=#%d records verification evidence the artifact format will "
            "not publish; holding the tick", issue.number,
        )
        return True
    if lookup.presence is not _pr_reports.ReportPresence.PRESENT:
        return _refuses_the_reading(reading, pending, lookup.presence)
    if lookup.landed_id is None:
        log.warning(
            "issue=#%d published verification evidence revision %d and could "
            "not read the comment it landed as; holding the tick",
            issue.number, pending.revision,
        )
        return True
    return _settling.settles(reading, pending, lookup.landed_id)


def _settlement_room(
    reading: _proof.ProofReading, pending: _records.PendingEvidence,
) -> ReportEvidence | None:
    """Refuse a post whose settlement the pinned comment as it stands could not record, or None.

    The settlement is staged at its widest, or refused
    (`verification_record_state.settled_payload`), and
    prepared with the prerequisites and the fields of the settlement's own
    commit (`verification_settling.SETTLES`), the artifact's ledger entry
    reserved against the ledger as the comment carries it now
    (`verification_comments.RESERVED_LEDGER`). Room to invalidate the evidence
    is measured again over the prepared candidate, since the comment it is laid
    over may have grown. Whether a refused preparation holds the tick is
    `verification_durable.refusal_of`'s to say.
    """
    widest = _record_state.settled_payload(reading.state, pending)
    if widest is None:
        return _NO_ROOM
    prepared = _commit.prepare(
        reading.gh, reading.issue, _durable.guarded(reading.state, _settling.SETTLES, reading.rests_on), widest,
        _verification_comments.RESERVED_LEDGER,
    )
    refused = _durable.refusal_of(prepared)
    if refused is not None:
        if prepared.fields:
            reading.observes(refused)
        return refused
    invalidated = PinnedState(state_data=prepared.reading.state_data)
    return None if _settlement.retire_current_evidence(invalidated) else _NO_ROOM


def _stops_before_the_post(reading: _proof.ProofReading, pending: _records.PendingEvidence) -> bool | None:
    """Whether the tick stops short of the post, logged; None where the artifact may go out.

    The settlement's room first (`_settlement_room`), whose refusal leaves any
    transaction owed, a carry included. Then, behind that and every request of
    the proof, the readings no guarded commit holds
    (`verification_unguarded.unguarded_refusal`). An issue that would not read
    again or stopped being live work writes nothing; any other refusal of
    theirs short of a reading nobody could take is put to `abandons_afresh` for
    a transaction `verification_carries.abandons_on_refusal` names, and leaves
    the rest owed.
    """
    unsettled = _settlement_room(reading, pending)
    if unsettled is not None:
        log.warning(
            "issue=#%d cannot settle verification evidence revision %d over its "
            "pinned comment as it stands (%s); leaving the artifact unpublished "
            "and still owed", reading.issue.number, pending.revision, unsettled.refusal,
        )
        return unsettled.holds
    behind, refused = unguarded_refusal(reading, reading.state, pending)
    if refused is None:
        return None
    log.info(
        "issue=#%d is not publishing verification evidence revision %d: %s; leaving it owed",
        reading.issue.number, pending.revision, refused.refusal,
    )
    abandoned = abandons_on_refusal(pending, anchored=reading.anchored is not None)
    if behind is None or refused.holds or not abandoned:
        return refused.holds
    return abandons_afresh(reading, pending)


def _refuses_the_reading(
    reading: _proof.ProofReading,
    pending: _records.PendingEvidence,
    presence: _pr_reports.ReportPresence,
) -> bool:
    """Whether one reading short of PRESENT stops the tick, logged either way.

    UNCONFIRMED holds, since the artifact may well be there. Any other is a
    definite answer about content a human owns, over which a transaction
    `verification_carries.abandons_on_refusal` names is put to
    `abandons_afresh`. The answer
    is kept as the refusal it is before the abandonment is tried
    (`ProofReading.observes`), so a caller collecting them still has it where
    the abandonment's own reading goes unanswered.
    """
    issue = reading.issue
    if presence is _pr_reports.ReportPresence.UNCONFIRMED:
        log.warning(
            "issue=#%d could not confirm verification evidence revision %d on "
            "its pull request; holding the tick", issue.number, pending.revision,
        )
        return True
    log.info(
        "issue=#%d cannot settle verification evidence revision %d (%s); "
        "standing down", issue.number, pending.revision, presence.value,
    )
    reading.observes(_EDITED)
    if abandons_on_refusal(pending, anchored=reading.anchored is not None):
        return abandons_afresh(reading, pending)
    return False
