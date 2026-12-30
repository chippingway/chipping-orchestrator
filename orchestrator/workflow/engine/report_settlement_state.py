# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a settled transaction leaves behind: one current report, one handoff.

Neither carries the report text. What the text is for is publication, and once
that has happened GitHub holds it -- keeping a second copy on the pinned comment
would double the record's cost for a value nothing reads back and let the two
disagree the moment somebody edits the comment.

Both writers refuse rather than store what their own readers would not hand
back, and both records are CLAIMED by the mere presence of their key
(`carries_settled_record`).

What each record answers, and why both land in the write that drops the pending
record, is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    handoff_fields as _handoffs,
    record_round_trips as _round_trips,
    report_record_fields as _fields,
    report_record_keys as _keys,
    report_records as _records,
)

# What the handoff is written and read with where it differs from an evidence
# handoff: the commit is written under the subject's key, and the receipt is
# held to the header's spelling alone.
_HANDOFF = _handoffs.HandoffSpelling(record=_records.ReportHandoff, head=_keys.SHA)


def carries_settled_record(state: _pinned_state.PinnedState) -> bool:
    """Whether this issue CLAIMS either settled record, readable or not.

    Presence rather than meaning, and `null` is a CLAIM here, which is where
    this parts company with the pending record: nothing clears either record,
    so a key holding `null` is a truncated write or a hand edit rather than a
    resting state.
    """
    return any(
        state.carries(key)
        for key in (_records.CURRENT_REPORT, _records.REPORT_HANDOFF)
    )


def read_current_report(
    state: _pinned_state.PinnedState,
) -> _records.CurrentReport | None:
    """Return the report this issue settled last, or None for none readable.

    None is both an issue that has published no report under this record and
    one whose record cannot be acted on. Whether the pull request still
    carries the report is `report_settled_reading`'s to say.
    """
    recorded = state.get(_records.CURRENT_REPORT)
    if not isinstance(recorded, dict):
        return None
    return _current_from(recorded)


def record_current_report(
    state: _pinned_state.PinnedState, current: _records.CurrentReport,
) -> bool:
    """Record `current` as the report settled last, or refuse to.

    Replaces the one recorded before. False, with nothing written, where this
    owner's own READER would not hand the record back identically, such as a
    report about one pull request with a location on another. The caller owns
    the write.
    """
    trip = _round_trips.round_trips(_current_object, _current_from, current)
    if not trip:
        return False
    state.set(_records.CURRENT_REPORT, trip.written)
    return True


def read_handoff(
    state: _pinned_state.PinnedState,
) -> _records.ReportHandoff | None:
    """Return the completed handoff this issue records, or None for none readable (`handoff_fields`)."""
    return _HANDOFF.read(state.get(_records.REPORT_HANDOFF))


def record_handoff(
    state: _pinned_state.PinnedState, handoff: _records.ReportHandoff,
) -> bool:
    """Record that one transaction finished, or refuse to.

    Replaces the one recorded before, since the question is never "did some
    handoff happen" but "did THIS one". False, with nothing written, where its
    own reader would not hand it back identically. The settling LABEL is
    written only where the caller could read one. The caller owns the write.
    """
    trip = _round_trips.round_trips(_HANDOFF.recorded, _HANDOFF.read, handoff)
    if not trip:
        return False
    state.set(_records.REPORT_HANDOFF, trip.written)
    return True


def _current_object(current: _records.CurrentReport) -> dict:
    """The pinned object one current report is recorded as.

    The mode only where the caller named one, since the member is additive.
    """
    recorded = {
        **_fields.subject_fields(current.subject),
        _keys.REVISION: current.report_revision,
        _keys.CONTENT_DIGEST: current.content_revision,
        **_fields.location_fields(current.location),
    }
    if current.mode is not None:
        recorded[_keys.MODE] = str(current.mode)
    return recorded


def _current_from(recorded: dict) -> _records.CurrentReport | None:
    """Return the current report one recorded object is, or None for damage.

    The location is bound to the subject's pull request, exactly as a pending
    verification's is.

    The mode, which road settled the report, is additive: a record without
    the member reads back naming no road, while one carrying any value
    that is no mode -- `null` included, which no writer here spells -- is
    damage.
    """
    subject = _fields.subject_from(recorded)
    location = _fields.location_from(recorded)
    revision = _pinned_values.as_recorded_number(recorded.get(_keys.REVISION))
    digest = _formats.as_hex(
        recorded.get(_keys.CONTENT_DIGEST), _formats.DIGEST_LENGTHS,
    )
    if subject is None or location is None or not revision or not digest:
        return None
    if location.pr_number != subject.pr_number:
        return None
    mode = _pinned_values.as_member(_records.ReportMode, recorded.get(_keys.MODE))
    if mode is None and _keys.MODE in recorded:
        return None
    return _records.CurrentReport(
        subject=subject,
        report_revision=revision,
        content_revision=digest,
        location=location,
        mode=mode,
    )
