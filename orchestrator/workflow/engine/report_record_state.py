# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pending transaction's round trip through the pinned comment.

A transaction is staged only where this owner's own reader would hand it back
unchanged and the comment has room both for it and for the settlement that
ends it, measured through the owners that make those writes. A refused record
is never truncated, and the refusal says which of the two it was.

When the record goes down, what its settlement reserves room for, and why the
room is measured again at publication are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import importlib

from orchestrator.github import pinned_state as _pinned_state, pinned_wire_format as _pinned_wire_format
from orchestrator.github.pull_request_reports import ReportLocation
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.typed_values.pinned_values import MAX_RECORDED_NUMBER
from orchestrator.workflow.engine import (
    comments as _comments,
    report_consumed_values as _consumed,
    report_record_fields as _fields,
    report_record_reading as _reading,
    report_record_room as _room,
    report_records as _records,
    report_settlement_state as _settlement,
    stage_targets as _stage_targets,
)
from orchestrator.workflow.engine.record_round_trips import round_trips
from orchestrator.workflow.engine.report_record_values import RecordRefusal
from orchestrator.workflow.state import WorkflowLabel

# The two values a settlement will hold that are measured at their widest,
# whatever the transaction says of them: the digest the report's text hashes
# to, and the comment id it sits under -- recorded as the report's exact
# location, and for a post reserved in the comment-id ledger too. A whole digest, and
# the ceiling every recorded number is already held to, so neither is sized
# here smaller than it lands.
_WIDEST_DIGEST = "f" * max(_formats.DIGEST_LENGTHS)

_WIDEST_IDENTITY = MAX_RECORDED_NUMBER

_INVALID = RecordRefusal.INVALID_RECORD

# The widest label a settlement can record itself under. WHICH label that is
# depends on where the issue has got to by the time the settlement reads it, a
# question no record can answer for itself -- so the reservation takes the
# longest spelling the vocabulary has, and no member that lands is wider.
_WIDEST_LABEL = max(WorkflowLabel, key=lambda label: len(str(label)))


def carries_pending_report(state: _pinned_state.PinnedState) -> bool:
    """Whether this issue CLAIMS a transaction, whatever the record holds.

    Presence rather than meaning: `read_pending_report` answers None both for
    a record it cannot act on and for an issue that has none. `null` is an
    absence rather than a claim, because it is what `clear_pending_report`
    leaves.
    """
    if not state.carries(_records.PENDING_REPORT):
        return False
    return state.get(_records.PENDING_REPORT) is not None


def read_pending_report(
    state: _pinned_state.PinnedState,
) -> _records.PendingReport | None:
    """Return the transaction this issue has outstanding; None for none, or for a record this build cannot act on."""
    recorded = state.get(_records.PENDING_REPORT)
    if not isinstance(recorded, dict):
        return None
    return _reading.pending_from(recorded)


def stage_pending_report(
    state: _pinned_state.PinnedState, pending: _records.PendingReport, *, escaped_in_full: bool = False,
) -> _room.RecordingRefusal | None:
    """Stage one transaction onto the pinned state, or say why it is refused.

    None is staged. Nothing is written on a refusal, so the caller's state is
    exactly as it was found. The reading is asked first: a record this owner's
    reader would not hand back identically is refused with that reading's
    `RecordRefusal`, or `INVALID_RECORD` where it names none, as is one whose
    settlement cannot be built, since no room makes either publishable. A record
    that reads and does not fit is refused with the `CommentOverflow` naming the
    first measured comment that came out too large: the record's own write or
    its settlement (`settled_payload`), over this comment as it stands and then
    over the same comment carrying the widest code-publication receipt
    (`report_record_room.with_later_writes`) -- reserved whether or not the
    commit is out already, since a later push onto it rewrites that receipt.

    The caller owns the write.

    `escaped_in_full` measures every comment as it renders with each
    terminator escaped (`fits_the_comment`), for a caller reserving this
    transaction's room ahead of a record that is not written yet.
    """
    trip = round_trips(_fields.pending_object, _reading.pending_or_refusal, pending)
    if not trip:
        return trip.read if isinstance(trip.read, RecordRefusal) else _INVALID
    for later in (_room.LaterWrites(), _room.LaterWrites(receipt=True)):
        carried = later.over(state)
        settled = settled_payload(carried, pending)
        if settled is None:
            return _INVALID
        carried.set(_records.PENDING_REPORT, trip.written)
        if not fits_the_comment(carried.state_data, escaped_in_full=escaped_in_full):
            return _room.CommentOverflow.of(
                carried.state_data, _room.MeasuredWrite.RECORD, later, escaped_in_full=escaped_in_full,
            )
        if not fits_the_comment(settled, escaped_in_full=escaped_in_full):
            return _room.CommentOverflow.of(
                settled, _room.MeasuredWrite.SETTLEMENT, later, escaped_in_full=escaped_in_full,
            )
    state.set(_records.PENDING_REPORT, trip.written)
    return None


def record_pending_report(
    state: _pinned_state.PinnedState, pending: _records.PendingReport,
) -> bool:
    """Stage one transaction onto the pinned state, or refuse to.

    `stage_pending_report` with its reason dropped.
    """
    return stage_pending_report(state, pending) is None


def fits_the_comment(staged: dict, *, escaped_in_full: bool = False) -> bool:
    """Whether the comment one staged payload writes is one GitHub accepts.

    `escaped_in_full` measures it with every terminator escaped, never as the
    unescaped rendering the writer falls back to past the ceiling
    (`pinned_state_body`).
    """
    written = len(_pinned_wire_format.pinned_state_body(staged, escaped_in_full=escaped_in_full))
    return written <= _pinned_wire_format.MAX_PINNED_BODY


def settled_payload(
    state: _pinned_state.PinnedState,
    pending: _records.PendingReport,
    current: _records.CurrentReport | None = None,
    handoff: _records.ReportHandoff | None = None,
) -> dict | None:
    """Return the payload settling this transaction would leave behind, or None.

    More than the settlement's two records: the watermarks the run
    consumed, the round and bookmarks its route closes, the ledger entry
    reserved for a publication's post, the writes of the reviewer round behind it, and
    the fixing stage's hand-back only where these spends RAISE the mark that
    earns one. Each is built through the owner that performs it, so a field
    added there moves this measurement with it. What each is reserved for is
    in `docs/state-machine.md#pinned-state` ("Pinned state").

    Without `current` and `handoff` the two records are measured with the
    digest, comment id, and label at their widest. Given, they are the records of a settlement whose report is
    already posted or re-read, measured as they will land -- and over a
    `state` a post's comment id was already offered to, so no entry is
    reserved.

    None where either settled write refuses the record this transaction would
    hand it: a measurement that quietly skipped a write it could not make
    would report a settlement smaller than the one that has to happen.
    """
    settled = _pinned_state.PinnedState(state_data=dict(state.state_data))
    if current is None and pending.mode is _records.ReportMode.PUBLISH:
        _comments._reserve_comment_slot(settled, _WIDEST_IDENTITY)
    importlib.import_module(
        _stage_targets._VALIDATING_REVIEW_RECORDS_OWNER,
    ).reserves_the_round(settled)
    _consumed.advance_consumed(settled, pending.watermarks)
    _consumed.close_bookkeeping(settled, pending.spends)
    recorded = _settlement.record_current_report(settled, current or _records.CurrentReport(
        subject=pending.subject,
        report_revision=pending.report_revision,
        content_revision=_WIDEST_DIGEST,
        location=ReportLocation(
            pr_number=pending.subject.pr_number, comment_id=_WIDEST_IDENTITY,
        ),
        mode=pending.mode,
    ))
    handed = _settlement.record_handoff(settled, handoff or _records.ReportHandoff(
        receipt=pending.receipt,
        pr_number=pending.subject.pr_number,
        report_revision=pending.report_revision,
        source_sha=pending.subject.source_sha,
        settled_under=_WIDEST_LABEL,
    ))
    if not recorded or not handed:
        return None
    if any(pair[0] == _records.SETTLED_ROUND for pair in pending.spends):
        importlib.import_module(
            _stage_targets._FIXING_ROUND_MARKS_OWNER,
        )._stamps_the_round_handed_back(settled)
    clear_pending_report(settled)
    return settled.state_data


def clear_pending_report(state: _pinned_state.PinnedState) -> None:
    """Drop the transaction, whatever ended it.

    The key stays on the comment holding `null`, which both readers above
    answer for as they answer for an issue that never had one.
    """
    state.set(_records.PENDING_REPORT, None)
