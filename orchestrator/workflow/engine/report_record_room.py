# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which measurement of the pinned comment refused a report record, and by how much.

A report record is accepted only where the comment its own write leaves, the
transaction a delivered report is later bound into, and the settlement that ends
it each fit, measured over the comment as it stands with the later writes named
below reserved beside them. Room any other write takes afterwards is no part of
that answer: the binding and the settlement are each measured again.
A refusal at any of those is about the comment's ROOM rather than the
record, so it is an answer of its own, apart from the `RecordRefusal` a record's
reading gives, and given only where one of those measurements actually failed.
Neither answer is pinned: the comment records a report or does not, never why.
The worlds those later writes make are built here as well, because they are what
an overflow names. What is reserved, and why, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, replace
from enum import StrEnum

from orchestrator.github import pinned_state as _pinned_state, pinned_wire_format as _pinned_wire_format
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    report_record_values as _record_values,
    stage_targets as _stage_targets,
)
from orchestrator.workflow.stages.implementing import late_publication_state as _late_publication_state

# The widest commit either member of the code-publication receipt is recorded
# at, whatever commit the record itself names.
_WIDEST_COMMIT = "f" * max(_formats.COMMIT_LENGTHS)

# The pull request the receipt names, at the ceiling every recorded number is
# already held to.
_WIDEST_IDENTITY = _pinned_values.MAX_RECORDED_NUMBER


class MeasuredWrite(StrEnum):
    """Which write's comment a record was measured against.

    `RECORD` is the comment the record's own write leaves, a delivered
    report's, a transaction's, or a captured completion's. `BINDING` is the transaction a delivered
    report becomes once its code reaches a pull request, reserved when the
    delivery is accepted because the binding happens after the push.
    `SETTLEMENT` is the write that ends a transaction once its report is out.
    """

    RECORD = "record"
    BINDING = "binding"
    SETTLEMENT = "settlement"


@dataclass(frozen=True)
class LaterWrites:
    """Which writes landing after a record the measured comment carried.

    `receipt` is the code-publication receipt (`late_publication_state`), and
    `hand_back` the stale-approval hand-back `in_review` writes. Neither is the
    record's own write, so a refusal carrying one is room other roads spend.
    """

    receipt: bool = False
    hand_back: bool = False

    def over(
        self, state: _pinned_state.PinnedState,
    ) -> _pinned_state.PinnedState:
        """The same comment, carrying these writes (`with_later_writes`)."""
        return with_later_writes(
            state, receipt=self.receipt, hand_back=self.hand_back,
        )


@dataclass(frozen=True)
class CommentOverflow:
    """One measured comment past what GitHub accepts, and which one it was.

    `size` is the body the comment renders to and `limit` the most a pinned
    comment may be, both counted the way `pinned_state_body` renders them.
    """

    write: MeasuredWrite
    later: LaterWrites
    size: int
    limit: int

    @classmethod
    def of(
        cls, staged: dict, write: MeasuredWrite, later: LaterWrites, *, escaped_in_full: bool = False,
    ) -> CommentOverflow:
        """The overflow one staged payload is, once the fit test refused it.

        Built only after `report_record_state.fits_the_comment` has said no,
        so the refusal and the size it reports are one rendering's: the
        ceiling is decided there, and this names what was measured against it
        -- escaped in full where that test was asked so.
        """
        return cls(
            write=write,
            later=later,
            size=len(_pinned_wire_format.pinned_state_body(staged, escaped_in_full=escaped_in_full)),
            limit=_pinned_wire_format.MAX_PINNED_BODY,
        )


# Every answer a refused record gives: its own reading's, or the room it lacks.
RecordingRefusal = _record_values.RecordRefusal | CommentOverflow


def through_the_binding(
    refusal: RecordingRefusal | None, handed: LaterWrites,
) -> RecordingRefusal | None:
    """The reserved transaction's refusal, as the delivery reserving it hears it.

    A delivered report is accepted only where the transaction it becomes would
    be, and that transaction is measured by its own writer -- whose RECORD is,
    from the delivery's side, the BINDING. Its settlement stays a settlement,
    its receipt stays what that writer measured, and the hand-back is the one
    the delivery's own road reserved under it, which the transaction's writer
    never asks about. Anything but an overflow is passed on as it came.
    """
    if not isinstance(refusal, CommentOverflow):
        return refusal
    write = refusal.write
    if write is MeasuredWrite.RECORD:
        write = MeasuredWrite.BINDING
    return replace(
        refusal,
        write=write,
        later=replace(refusal.later, hand_back=handed.hand_back),
    )


def with_later_writes(
    state: _pinned_state.PinnedState,
    *,
    receipt: bool = False,
    hand_back: bool = False,
) -> _pinned_state.PinnedState:
    """The same comment, carrying a write that lands on it after a record.

    What each write is, `LaterWrites` says. The hand-back is reserved at its
    widest, the one that owes a publication, since the narrower one writes a
    strict subset.

    Both are written through the owners that write them for real rather than
    spelled again here, so a member added to either moves every reservation
    taken against it.
    """
    reserved = _pinned_state.PinnedState(state_data=dict(state.state_data))
    if receipt:
        _late_publication_state._record_publication(
            reserved, _WIDEST_COMMIT, _WIDEST_COMMIT, _WIDEST_IDENTITY,
        )
    if hand_back:
        importlib.import_module(
            _stage_targets._IN_REVIEW_HANDOFF_OWNER,
        ).stages_the_handoff(reserved, owed_publication=True)
    return reserved
