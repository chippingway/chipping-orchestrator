# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one spelling both settled handoffs are written and read through.

A developer report's settlement and a verification transaction's each leave a
handoff saying which transaction finished: its receipt, its pull request, its
revision, the head it was about, and the workflow label the issue carried as
the settlement landed. The two are written and read alike in everything but
what a `HandoffSpelling` names -- the record read into, the key the head is
written under, and whether the receipt has to spell the revision -- so a check
or a member added to one handoff is one the other gets too, rather than one of
two copies.

Each family declares its own row beside the rest of its settled records
(`report_settlement_state`, `verification_settled_fields`) rather than in one
table here, because the evidence records import an owner that reads the
report family's settled records (`review_subjects`), and a table naming both
record types would close that ring. So this owner imports neither record
module.

A handoff is read fail-closed and whole. A value that is no object, a
receipt, pull request, revision, or head that does not read, and a receipt not
spelling its own revision where the row asks it to are each no handoff: a
handoff nobody can read is not evidence that a transaction finished. The
receipt is held to the spelling the transaction it settled carries, because
the two are compared, and one that reads here in a shape the other reader
refuses could never match the transaction it claims and would leave that
transaction replaying forever. The settling label is the one member an
absence is allowed on, since a handoff written before it existed carries none
-- so it is written only where one was read -- but a value that is no label,
`null` included, which no writer spells, is damage: read as an absence it
would say a settlement happened somewhere nobody can name rather than that
the record is wrong.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import astuple, dataclass
from typing import Any

from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import report_record_keys as _keys, report_record_values as _record_values
from orchestrator.workflow.state import WorkflowLabel


@dataclass(frozen=True)
class HandoffSpelling:
    """What one family's handoff is written and read with, where the two differ.

    Both handoff records declare their members in one order -- the receipt,
    the pull request, the revision, the head, and the settling label -- and
    `record` is built from them in that order. `head` is the key the head is
    written under. `receipt_names`, where given, is what a receipt has to
    satisfy beside its revision: an evidence receipt spells its own revision,
    while a report receipt is held to the header's spelling alone.
    """

    record: Callable[..., Any]
    head: str
    receipt_names: Callable[[str, int], bool] | None = None

    def recorded(self, handoff: Any) -> dict[str, Any]:
        """The pinned object one handoff is recorded as, the settling label only where one was read."""
        members = (_keys.RECEIPT, _keys.PR, _keys.REVISION, self.head, _keys.SETTLED_UNDER)
        written = dict(zip(members, astuple(handoff), strict=True))
        under = written.pop(_keys.SETTLED_UNDER)
        if under is not None:
            written[_keys.SETTLED_UNDER] = str(under)
        return written

    def read(self, recorded: object) -> Any | None:
        """The handoff one recorded object is, or None for damage."""
        if not isinstance(recorded, dict):
            return None
        receipt = _record_values.as_receipt(recorded.get(_keys.RECEIPT))
        pr_number = _pinned_values.as_recorded_number(recorded.get(_keys.PR))
        revision = _pinned_values.as_recorded_number(recorded.get(_keys.REVISION))
        head = _formats.as_hex(recorded.get(self.head), _formats.COMMIT_LENGTHS)
        under = _pinned_values.as_member(WorkflowLabel, recorded.get(_keys.SETTLED_UNDER))
        if not (receipt and pr_number and revision and head):
            return None
        if self.receipt_names is not None and not self.receipt_names(receipt, revision):
            return None
        if under is None and _keys.SETTLED_UNDER in recorded:
            return None
        return self.record(receipt, pr_number, revision, head, under)
