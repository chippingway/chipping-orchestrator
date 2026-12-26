# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned objects current evidence and a handoff are written as.

Current evidence carries the whole binding, because it is what a later reader
proves against the world before relying on it and what a carry-forward is
decided from. A handoff carries only what says WHICH transaction finished --
the receipt, the pull request, the revision, and the head -- since the artifact
itself stays on the pull request and a second copy on the pinned comment would
only be a second thing to disagree with it. A history entry is written by
`verification_history_fields` over the same binding, and the members
`record_members` reads here for both. Every key is spelled once, by
`verification_record_keys` or, for the members a report record writes the same
way, by `report_record_keys`.

Every reader here refuses what its own writer would not have produced, and
answers None for it. The handoff is written and read through the spelling a
developer report's handoff shares (`handoff_fields`), with what differs
between the two named in this owner's row of it (`HANDOFF`). The state owner above decides
what a refusal means for each record, which differs: an unreadable current
record is no current evidence, and an unreadable handoff proves no
transaction finished.
"""
from __future__ import annotations

from typing import Any

from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    handoff_fields as _handoffs,
    report_record_keys as _report_keys,
    report_record_values as _record_values,
    verification_record_fields as _fields,
    verification_record_keys as _keys,
    verification_records as _records,
)

# What a handoff is written and read with where it differs from a report's: the
# head is written under its own key, and the receipt has to spell the revision.
HANDOFF = _handoffs.HandoffSpelling(
    record=_records.EvidenceHandoff,
    head=_keys.HEAD,
    receipt_names=_records.PendingEvidence.receipt_names,
)


def current_object(current: _records.CurrentEvidence) -> dict[str, Any]:
    """The pinned object current evidence is recorded as."""
    return {
        _report_keys.RECEIPT: current.receipt,
        _report_keys.REVISION: current.revision,
        **_fields.binding_fields(current.binding),
        _report_keys.CONTENT_DIGEST: current.content_revision,
        _keys.COMMENT: current.comment_id,
        _keys.PASSED: current.passed,
    }


def current_from(recorded: object) -> _records.CurrentEvidence | None:
    """The current evidence one recorded object is, or None for damage."""
    if not isinstance(recorded, dict):
        return None
    members = record_members(recorded)
    binding = _fields.binding_from(recorded)
    comment_id = _pinned_values.as_recorded_number(recorded.get(_keys.COMMENT))
    if members is None or binding is None or not comment_id:
        return None
    return _records.CurrentEvidence(**members, binding=binding, comment_id=comment_id)


def record_members(recorded: dict) -> dict[str, Any] | None:
    """What every current and history record carries, read as their writers spell it.

    The receipt, the revision, the evidence digest, and the pass flag,
    returned as the keyword arguments those records are built from, or None
    where any of them is not what the writers spell -- a receipt naming
    another revision than the record's included.
    """
    receipt = _record_values.as_receipt(recorded.get(_report_keys.RECEIPT))
    revision = _pinned_values.as_recorded_number(recorded.get(_report_keys.REVISION))
    digest = _formats.as_hex(recorded.get(_report_keys.CONTENT_DIGEST), _formats.DIGEST_LENGTHS)
    passed = recorded.get(_keys.PASSED)
    if not (receipt and revision and digest) or not isinstance(passed, bool):
        return None
    if not _records.PendingEvidence.receipt_names(receipt, revision):
        return None
    return {
        "receipt": receipt,
        "revision": revision,
        "content_revision": digest,
        "passed": passed,
    }
