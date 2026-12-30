# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one recorded object reads back as, or why it reads back as nothing.

The read half of both outstanding records -- the report a run delivered and the
transaction it is bound into -- apart from the writes that stage either. A
record short of any member is refused whole, because the members are proved
together: a transaction bound to a pull request nobody checked, on a branch
nobody resolved, over a commit nobody named is not a weaker transaction, it is
one this build cannot act on.

Each record is read once, into either the record or the `RecordRefusal` saying
why there is none, and the optional readers are that one reading with the
reason dropped. The answer is the report's own refusal only where every other
member its mode owns read: a content refusal says the text is what to correct,
and a record whose identity, routing, or bookkeeping will not read is invalid
whatever its report says.
"""
from __future__ import annotations

from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    report_consumed_values as _consumed,
    report_record_fields as _fields,
    report_record_keys as _keys,
    report_record_values as _record_values,
    report_records as _records,
)
from orchestrator.workflow.late_split import spends as _spends
from orchestrator.workflow.state import WorkflowLabel

_INVALID = _record_values.RecordRefusal.INVALID_RECORD


def pending_or_refusal(
    recorded: dict,
) -> _records.PendingReport | _record_values.RecordRefusal:
    """Return the transaction one recorded object is, or why it is none."""
    identity = _identity_of(recorded)
    routing = _routing_of(recorded)
    if identity is None or routing is None:
        return _INVALID
    carried = _carried_by_mode(recorded, routing["mode"])
    if isinstance(carried, _record_values.RecordRefusal):
        return carried
    # A location has to be on the subject's own pull request; a publication
    # carries none.
    location = carried.get("location")
    if location is not None and location.pr_number != identity["subject"].pr_number:
        return _INVALID
    return _records.PendingReport(**identity, **routing, **carried)


def pending_from(recorded: dict) -> _records.PendingReport | None:
    """Return the transaction one recorded object is, or None for damage."""
    read = pending_or_refusal(recorded)
    return None if isinstance(read, _record_values.RecordRefusal) else read


def delivered_or_refusal(
    recorded: dict,
) -> _records.DeliveredReport | _record_values.RecordRefusal:
    """Return the delivered report one recorded object is, or why it is none."""
    receipt = _record_values.as_receipt(recorded.get(_keys.RECEIPT))
    revision = _pinned_values.as_recorded_number(recorded.get(_keys.REVISION))
    requirements = _formats.as_hex(
        recorded.get(_keys.REQUIREMENTS), _formats.DIGEST_LENGTHS,
    )
    routing = _routing_of(recorded)
    if not receipt or not revision or not requirements or routing is None:
        return _INVALID
    carried = _carried_by_mode(recorded, routing["mode"])
    if isinstance(carried, _record_values.RecordRefusal):
        return carried
    return _records.DeliveredReport(
        receipt=receipt,
        report_revision=revision,
        requirements_revision=requirements,
        **routing,
        **carried,
    )


def delivered_from(recorded: dict) -> _records.DeliveredReport | None:
    """Return the delivered report one recorded object is, or None for damage."""
    read = delivered_or_refusal(recorded)
    return None if isinstance(read, _record_values.RecordRefusal) else read


def _identity_of(recorded: dict) -> dict | None:
    """Return what the transaction IS, or None unless the record says whole."""
    receipt = _record_values.as_receipt(recorded.get(_keys.RECEIPT))
    subject = _fields.subject_from(recorded)
    revision = _pinned_values.as_recorded_number(recorded.get(_keys.REVISION))
    if not receipt or subject is None or not revision:
        return None
    return {
        "receipt": receipt, "subject": subject, "report_revision": revision,
    }


def _routing_of(recorded: dict) -> dict | None:
    """Return how the transaction completes, or None unless the record says.

    The mode and the route are vocabulary members, so a spelling this build
    does not know reads back as nothing rather than as a road it might take.
    The two pair groups are bounded by the tables that own them.
    """
    mode = _pinned_values.as_member(_records.ReportMode, recorded.get(_keys.MODE))
    route = _pinned_values.as_member(WorkflowLabel, recorded.get(_keys.ROUTE))
    watermarks = _consumed.recorded_pairs(
        recorded.get(_keys.WATERMARKS), _consumed.consumable,
    )
    spends = _consumed.recorded_pairs(recorded.get(_keys.SPENDS), _spends.spendable)
    if mode is None or route is None or watermarks is None or spends is None:
        return None
    return {"mode": mode, "route": route, "watermarks": watermarks, "spends": spends}


def _carried_by_mode(
    recorded: dict, mode: _records.ReportMode,
) -> dict | _record_values.RecordRefusal:
    """Return what one mode's transaction carries, or why it carries none.

    Each half is required by exactly one of the two modes. Read the other way
    round -- a text on a verification, a location on a publication -- the extra
    field is simply not consulted. A publication's refusal is its report's own,
    since the text is the one member a developer wrote and can correct.
    """
    if mode is _records.ReportMode.PUBLISH:
        report = recorded.get(_keys.REPORT)
        refused = _record_values.report_text_refusal(report)
        return {"report": report} if refused is None else refused
    location = _fields.location_from(recorded)
    digest = _formats.as_hex(
        recorded.get(_keys.CONTENT_DIGEST), _formats.DIGEST_LENGTHS,
    )
    if location is None or not digest:
        return _INVALID
    return {"location": location, "content_revision": digest}
