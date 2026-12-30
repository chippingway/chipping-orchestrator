# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pinned object one history entry is written as.

What an entry keeps, and why, is `verification_records.HistoricalEvidence`'s.
Its binding is written by `verification_record_fields` exactly as current
evidence writes it, and it carries no commands.
"""
from __future__ import annotations

from typing import Any

from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    report_record_keys as _report_keys,
    verification_record_fields as _fields,
    verification_record_keys as _keys,
    verification_records as _records,
    verification_settled_fields as _settled_fields,
)


def historical_object(entry: _records.HistoricalEvidence) -> dict[str, Any]:
    """The pinned object one history entry is recorded as."""
    return {
        _report_keys.RECEIPT: entry.receipt,
        _report_keys.REVISION: entry.revision,
        **_fields.binding_fields(entry.binding),
        _report_keys.CONTENT_DIGEST: entry.content_revision,
        _keys.PASSED: entry.passed,
        _keys.RETIRED: str(entry.retired),
        _keys.COMMENT: entry.comment_id,
    }


def historical_from(recorded: object) -> _records.HistoricalEvidence | None:
    """The history entry one recorded object is, or None for damage.

    `comment` is `null` exactly for an abandoned transaction
    (`verification_records.HistoricalEvidence`). Absent, `null` beside any other
    retirement, a comment beside an abandonment, or present and not an
    identity, it is damage.
    """
    if not isinstance(recorded, dict):
        return None
    members = _settled_fields.record_members(recorded)
    binding = _fields.binding_from(recorded)
    retired = _pinned_values.as_member(_records.Retirement, recorded.get(_keys.RETIRED))
    raw_comment = recorded.get(_keys.COMMENT, False)
    if members is None or binding is None or retired is None:
        return None
    if (raw_comment is None) != (retired is _records.Retirement.ABANDONED):
        return None
    comment_id = _pinned_values.as_recorded_number(raw_comment)
    if raw_comment is not None and comment_id is None:
        return None
    return _records.HistoricalEvidence(
        **members, binding=binding, retired=retired, comment_id=comment_id,
    )
