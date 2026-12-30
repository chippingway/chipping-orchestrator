# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The delivered report's round trip, and the transaction it is bound into.

The delivery, and the binding that exchanges it for the transaction, are each
staged whole or refused with the caller's state as it was found. What the record
holds, and what its acceptance reserves, are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    record_round_trips as _round_trips,
    report_record_fields as _fields,
    report_record_keys as _keys,
    report_record_reading as _reading,
    report_record_room as _room,
    report_record_state as _record_state,
    report_record_values as _record_values,
    report_records as _records,
)
from orchestrator.workflow.state import WorkflowLabel

_INVALID = _record_values.RecordRefusal.INVALID_RECORD

# Why a binding refused, the second in the words its caller logs and quotes. Two
# sentences rather than one because what clears them differs: room comes back
# on its own as the routes behind a deferred report write to the comment, and
# no room would ever make the second binding possible.
CROWDED_COMMENT = (
    "the pinned comment cannot carry the publication transaction this report "
    "would become"
)

UNBINDABLE_RECORD = (
    "this report cannot be bound to the publication its code reached"
)

# What most widths of `_WIDEST_SUBJECT` are filled with: one hex digit, since every field
# it stands in for is read as hex or as a slug half, and both are ASCII.
_FILLER = "f"

# The BRANCH is the one text that is not: it is filled with the codepoint whose
# JSON escape is widest, for the reason "Pinned state" gives at
# `docs/state-machine.md#pinned-state`.
_BRANCH_FILLER = "\U0001f600"

# The subject a delivered report will be bound to, at the widest every member of
# one can be recorded at, sized from the readers' own bounds rather than from a
# margin, so a field they widen moves this with it.
_WIDEST_SUBJECT = _records.ReportSubject(
    repo_slug="/".join((_FILLER * _record_values.MAX_SLUG_HALF,) * 2),
    pr_number=_pinned_values.MAX_RECORDED_NUMBER,
    branch=_BRANCH_FILLER * _record_values.MAX_BRANCH,
    source_sha=_FILLER * max(_formats.COMMIT_LENGTHS),
    requirements_revision=_FILLER * max(_formats.DIGEST_LENGTHS),
)


def carries_delivered_report(state: _pinned_state.PinnedState) -> bool:
    """Whether this issue CLAIMS a report it has not bound, whatever it holds.

    Presence rather than meaning: the reader below answers None both for an
    issue that delivered nothing and for a record nobody can act on.

    `null` is an absence, because that is what binding a delivery leaves: the
    drop writes the key rather than removing it.
    """
    if not state.carries(_records.DELIVERED_REPORT):
        return False
    return state.get(_records.DELIVERED_REPORT) is not None


def read_delivered_report(
    state: _pinned_state.PinnedState,
) -> _records.DeliveredReport | None:
    """Return the report this issue has delivered and not bound, or None.

    None covers both an issue that recorded nothing and a record this build
    cannot act on. `carries_delivered_report` beside this is what tells them
    apart.
    """
    recorded = state.get(_records.DELIVERED_REPORT)
    if not isinstance(recorded, dict):
        return None
    return _reading.delivered_from(recorded)


def stage_delivered_report(
    state: _pinned_state.PinnedState, delivered: _records.DeliveredReport, *, escaped_in_full: bool = False,
) -> _room.RecordingRefusal | None:
    """Stage one completed run's report onto the pinned state, or say why not.

    None is staged. A refusal is a `RecordRefusal` where this owner's reader
    would not hand the record back identically, or the reserved transaction's
    writer refuses it for its own reading, and a `CommentOverflow` where the
    comment could not carry the record, the TRANSACTION it will be bound into,
    or that transaction's settlement.
    Nothing is written on a refusal, so the caller's state is exactly as it was
    found, a delivery already standing there included. The caller owns the
    write.

    `escaped_in_full` measures every one of those comments so
    (`report_record_state.fits_the_comment`).
    """
    trip = _round_trips.round_trips(_delivered_object, _reading.delivered_or_refusal, delivered)
    if not trip:
        return trip.read if isinstance(trip.read, _record_values.RecordRefusal) else _INVALID
    refused = _room_refusal(state, delivered, trip.written, escaped_in_full)
    if refused is None:
        state.set(_records.DELIVERED_REPORT, trip.written)
    return refused


def clear_delivered_report(state: _pinned_state.PinnedState) -> None:
    """Drop the delivered report, bound or abandoned, leaving `null` under its key."""
    state.set(_records.DELIVERED_REPORT, None)


def binds_delivered_report(
    state: _pinned_state.PinnedState,
    delivered: _records.DeliveredReport,
    subject: _records.ReportSubject,
) -> str:
    """Stage the transaction this report becomes, or say why it cannot be.

    "" is bound. ONE staged write, because the two records claim the same
    report: a drop without the transaction beside it loses a finished run's
    work, and a transaction beside the delivery it came from is one report owed
    twice, which a later tick would bind over again. Built on a copy, a refusal
    leaves the caller's state exactly as it was found.

    A report that is not the one `state` CARRIES is refused, and so is a
    subject naming another requirements revision than the delivery froze, for
    the reasons in `docs/state-machine.md#pinned-state` ("Pinned state").
    Neither is about room, so both answer `UNBINDABLE_RECORD`.

    A transaction its own writer refuses is offered to an EMPTY comment to tell
    the two answers apart: accepted there, it is this comment that is full, and
    refused there too, no comment would ever hold it.
    """
    if read_delivered_report(state) != delivered:
        return UNBINDABLE_RECORD
    if subject.requirements_revision != delivered.requirements_revision:
        return UNBINDABLE_RECORD
    bound = _pinned_state.PinnedState(state_data=dict(state.state_data))
    clear_delivered_report(bound)
    pending = delivered.bound_to(subject)
    if _record_state.record_pending_report(bound, pending):
        state.state_data = bound.state_data
        return ""
    if _record_state.record_pending_report(_pinned_state.PinnedState(), pending):
        return CROWDED_COMMENT
    return UNBINDABLE_RECORD


def _delivered_object(delivered: _records.DeliveredReport) -> dict | None:
    """The pinned object one delivered report is recorded as, or None.

    None for a verification carrying no location, which has no half to record.
    """
    carried = _fields.carried_fields(delivered)
    if carried is None:
        return None
    return {
        _keys.RECEIPT: delivered.receipt,
        _keys.REVISION: delivered.report_revision,
        _keys.REQUIREMENTS: delivered.requirements_revision,
        **_fields.routing_fields(delivered),
        **carried,
    }


def _room_refusal(
    state: _pinned_state.PinnedState,
    delivered: _records.DeliveredReport,
    recorded: dict,
    escaped_in_full: bool,
) -> _room.RecordingRefusal | None:
    """Why the comment cannot carry this record or what it becomes, or None.

    This record's own write is measured over the comment as it stands and over
    the writes that land between it and the binding: the code-publication
    receipt, the stale-approval hand-back, and both. A route that makes no
    hand-back measures its two worlds twice,
    which costs two serializations and keeps the reading one shape.

    The transaction is reserved over the comment the BINDING leaves, that same
    hand-back included, bound to the widest subject one is recorded at -- a
    verification to its own location's pull request. Why each world is measured is in
    `docs/state-machine.md#pinned-state` ("Pinned state").

    The first comment past the ceiling is the answer, in that order: this
    record's own write, then the transaction it is reserved against, whose
    writer's refusal `report_record_room.through_the_binding` hands on.
    """
    handed = _room.LaterWrites(
        hand_back=delivered.route == WorkflowLabel.IN_REVIEW,
    )
    for later in (
        _room.LaterWrites(),
        _room.LaterWrites(receipt=True),
        handed,
        replace(handed, receipt=True),
    ):
        carried = later.over(state)
        carried.set(_records.DELIVERED_REPORT, recorded)
        if not _record_state.fits_the_comment(carried.state_data, escaped_in_full=escaped_in_full):
            return _room.CommentOverflow.of(
                carried.state_data, _room.MeasuredWrite.RECORD, later, escaped_in_full=escaped_in_full,
            )
    reserved = _WIDEST_SUBJECT
    if delivered.location is not None:
        reserved = replace(
            _WIDEST_SUBJECT, pr_number=delivered.location.pr_number,
        )
    exchanged = handed.over(state)
    clear_delivered_report(exchanged)
    return _room.through_the_binding(
        _record_state.stage_pending_report(
            exchanged, delivered.bound_to(reserved), escaped_in_full=escaped_in_full,
        ),
        handed,
    )
