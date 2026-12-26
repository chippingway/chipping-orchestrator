# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the report records read back as, and what a comment may carry.

The compatibility cases matter most: these keys arrive on issues that are
already running, and an issue that has never seen them has to read back as one
that owes nothing rather than as one whose obligation nobody can describe.
"""
from __future__ import annotations

import unittest
from dataclasses import replace
from unittest.mock import patch

from orchestrator.github import pinned_wire_format as _pinned_wire_format, pull_request_reports as _pull_request_reports
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    prompt_notes as _prompt_notes,
    report_record_reading as _reading,
    report_record_room as _room,
    report_record_state as _record_state,
    report_record_values as _record_values,
    report_records as _records,
    report_settlement_state as _settlement,
)
from orchestrator.workflow.stages.implementing import (
    late_publication_state as _publication_state,
)
from orchestrator.workflow.stages.validating import review_records as _review_records
from orchestrator.workflow.state import WorkflowLabel
from tests.workflow.engine import (
    report_delivery_test_support as delivery_support,
    report_record_test_support as support,
)

_OTHER_ROUND = 2

# The filler a crowding case fills the rest of the comment with.
_FILLER = "filler"

# What that filler is made of.
_CROWDING = "y"

# The receipt a second transaction on the same issue runs under.
_LATER_RECEIPT = "issue-7-report-2"

# The member of the settled record saying which road settled the report.
_MODE = "mode"

# The member of the handoff saying which workflow label the settlement landed
# under, which the reservation has to allow room for at its widest.
_SETTLED_UNDER = "under"

# A receipt the published report header could not carry verbatim, so no retry
# could ever find its own comment by it.
_UNCARRIABLE_RECEIPT = "issue 7 report 2"

# A number past what any identity or revision may be recorded as.
_BEYOND_RECORDED = _pinned_values.MAX_RECORDED_NUMBER + 1

# Why a recorded report reads back as nothing.
_REFUSAL = _record_values.RecordRefusal

# One report past the ceiling a recorded report is held to.
_OVERSIZED = "x" * (_record_values.MAX_REPORT_TEXT + 1)

# The settled write the case about an unbuildable settlement stubs refusing.
_HANDOFF_WRITER = "record_handoff"


# The widest either commit member of a publication receipt is recorded at.
_WIDEST_COMMIT = "f" * max(_formats.COMMIT_LENGTHS)

# One settled handoff as the reservation models it, for the room its own label
# member costs. That member has no counterpart on the pending record, so it is
# room the SETTLING write needs and the record's own write does not.
_WIDEST_HANDOFF = _records.ReportHandoff(
    receipt=support.RECEIPT,
    pr_number=support.PR_NUMBER,
    report_revision=1,
    source_sha=support.SOURCE_SHA,
    settled_under=_record_state._WIDEST_LABEL,
)


def _reserved() -> int:
    """What a record reserves on the comment for the writes that follow it.

    The comment-id entry publishing the report leaves, the receipt the
    publication gate writes when it pushes the commit, everything a round of
    the reviewer it is handed to writes, and the workflow label the
    settlement records itself under. All of them are read off the owners the
    measurement itself replays rather than spelled here, because what a
    crowding case has to allow for IS that measurement: a number of its own
    would pass while the reservation drifted away from it.
    """
    entered = PinnedState()
    _comments._reserve_comment_slot(entered, _pinned_values.MAX_RECORDED_NUMBER)
    _review_records.reserves_the_round(entered)
    _publication_state._record_publication(
        entered, _WIDEST_COMMIT, _WIDEST_COMMIT, _pinned_values.MAX_RECORDED_NUMBER,
    )
    labelled, bare = PinnedState(), PinnedState()
    _settlement.record_handoff(labelled, _WIDEST_HANDOFF)
    _settlement.record_handoff(bare, replace(_WIDEST_HANDOFF, settled_under=None))
    return (
        len(_pinned_wire_format.pinned_state_body(entered.state_data))
        - len(_pinned_wire_format.pinned_state_body({}))
        + len(_pinned_wire_format.pinned_state_body(labelled.state_data))
        - len(_pinned_wire_format.pinned_state_body(bare.state_data))
    )


_RESERVED = _reserved()


def _published(**fields) -> _records.PendingReport:
    """The publication fixture with one member replaced."""
    return replace(support.PUBLISHED, **fields)


def _verified(**fields) -> _records.PendingReport:
    """The verification fixture with one member replaced."""
    return replace(support.VERIFIED, **fields)


class LegacyCompatibilityTest(unittest.TestCase):
    """An issue that predates these records owes nothing and loses nothing."""

    def test_no_report_keys_owes_nothing(self) -> None:
        state = PinnedState()

        self.assertFalse(_record_state.carries_pending_report(state))
        self.assertIsNone(support.reads_back(state))
        self.assertIsNone(_settlement.read_current_report(state))
        self.assertIsNone(_settlement.read_handoff(state))

    def test_a_cleared_record_reads_as_absent(self) -> None:
        state = PinnedState()
        _record_state.record_pending_report(state, support.PUBLISHED)
        _record_state.clear_pending_report(state)

        self.assertIsNone(support.reads_back(state))

    def test_other_keys_are_untouched(self) -> None:
        state = PinnedState(state_data={
            "pr_number": support.PR_NUMBER,
            support.REVIEW_ROUND: _OTHER_ROUND,
        })

        _record_state.record_pending_report(state, support.PUBLISHED)

        self.assertEqual(state.get("pr_number"), support.PR_NUMBER)
        self.assertEqual(state.get(support.REVIEW_ROUND), _OTHER_ROUND)


class RoundTripTest(unittest.TestCase):
    """Each record reads back exactly what was written."""

    def test_each_transaction_round_trips(self) -> None:
        for shape, pending in (
            ("publication", support.PUBLISHED),
            ("verification", support.VERIFIED),
            # The description is a real location, and the only one whose
            # comment field is recorded as the `null` that means it.
            ("described", _verified(
                location=_pull_request_reports.ReportLocation(pr_number=support.PR_NUMBER),
            )),
        ):
            with self.subTest(shape=shape):
                state = PinnedState()

                self.assertIsNone(
                    _record_state.stage_pending_report(state, pending),
                )
                self.assertTrue(_record_state.carries_pending_report(state))
                self.assertEqual(support.reads_back(state), pending)

    def test_three_records_coexist(self) -> None:
        # None of the three replaces another. A second publication records its
        # transaction while the previous report and its receipt are still what
        # the pull request carries -- a reader handed the current report during
        # that window needs the one that landed, not the one being written --
        # and the settlement ending it is what replaces them.
        state = PinnedState()
        _settlement.record_current_report(state, support.CURRENT)
        _settlement.record_handoff(state, support.HANDOFF)
        later = _published(
            receipt=_LATER_RECEIPT, report_revision=support.REVISION + 1,
        )

        self.assertTrue(_record_state.record_pending_report(state, later))

        self.assertTrue(_record_state.carries_pending_report(state))
        self.assertTrue(_settlement.carries_settled_record(state))
        self.assertEqual(support.reads_back(state), later)
        self.assertEqual(
            _settlement.read_current_report(state), support.CURRENT,
        )
        self.assertEqual(_settlement.read_handoff(state), support.HANDOFF)

    def test_a_settlement_replaces_what_it_found(self) -> None:
        settling = replace(
            support.CURRENT, report_revision=support.REVISION + 1,
        )
        state = PinnedState()
        _settlement.record_current_report(state, support.CURRENT)
        _record_state.record_pending_report(state, support.PUBLISHED)

        _settlement.record_current_report(state, settling)
        _record_state.clear_pending_report(state)

        self.assertEqual(_settlement.read_current_report(state), settling)
        self.assertIsNone(support.reads_back(state))

    def test_a_settled_record_is_proved_first(self) -> None:
        # Stored, each of these reads back as damage on the very next tick, and
        # the issue then carries a settled record nobody can act on in place of
        # the one the report it just published deserved.
        for refused, writer, settling in (
            (
                "current location elsewhere",
                _settlement.record_current_report,
                replace(support.CURRENT, location=_pull_request_reports.ReportLocation(
                    pr_number=support.PR_NUMBER + 1,
                    comment_id=support.COMMENT_ID,
                )),
            ),
            (
                "current revision past the ceiling",
                _settlement.record_current_report,
                replace(support.CURRENT, report_revision=_BEYOND_RECORDED),
            ),
            (
                "handoff receipt no header could carry",
                _settlement.record_handoff,
                replace(support.HANDOFF, receipt=_UNCARRIABLE_RECEIPT),
            ),
            (
                "handoff revision past the ceiling",
                _settlement.record_handoff,
                replace(support.HANDOFF, report_revision=_BEYOND_RECORDED),
            ),
        ):
            with self.subTest(refused=refused):
                state = PinnedState()

                self.assertFalse(writer(state, settling))
                self.assertEqual(state.state_data, {})
                self.assertFalse(_settlement.carries_settled_record(state))

    def test_a_settlement_round_trips(self) -> None:
        state = PinnedState()

        _settlement.record_current_report(state, support.CURRENT)
        _settlement.record_handoff(state, support.HANDOFF)

        self.assertEqual(
            _settlement.read_current_report(state), support.CURRENT,
        )
        self.assertEqual(_settlement.read_handoff(state), support.HANDOFF)

    def test_the_settling_road_round_trips(self) -> None:
        # Which road settled a report is what a later re-read is held to. A
        # settlement written before the member existed carries none, and reads
        # back saying so rather than as damage -- which a value naming no road
        # is, `null` included, like any other member somebody rewrote.
        for mode in (*_records.ReportMode, None):
            with self.subTest(mode=mode):
                state = PinnedState()
                settling = replace(support.CURRENT, mode=mode)

                self.assertTrue(
                    _settlement.record_current_report(state, settling),
                )

                self.assertEqual(
                    _settlement.read_current_report(state), settling,
                )
                self.assertEqual(
                    _MODE in state.get(_records.CURRENT_REPORT), mode is not None,
                )
        for rewritten in ("rewritten", None):
            with self.subTest(rewritten=rewritten):
                state.set(
                    _records.CURRENT_REPORT, support.settled(mode=rewritten),
                )
                self.assertIsNone(_settlement.read_current_report(state))

    def test_the_reserved_settlement_names_its_road(self) -> None:
        # The room a record reserves is measured through the write that
        # settles it, and that write records the road AND the workflow label
        # it landed under: either one counted short leaves a record accepted at
        # the ceiling settling past it, with the report already posted and the
        # write that has to record it failing for the rest of the issue's life.
        #
        # The label is reserved at the widest spelling the vocabulary has,
        # because which label a settlement lands under depends on where the
        # issue has got to by then -- a question no record can answer for
        # itself, and one the real write answers with something no wider.
        widest = max(len(str(label)) for label in WorkflowLabel)
        for pending in (support.PUBLISHED, support.VERIFIED):
            with self.subTest(mode=pending.mode):
                reserved = _record_state.settled_payload(PinnedState(), pending)

                self.assertEqual(
                    reserved[_records.CURRENT_REPORT].get(_MODE),
                    str(pending.mode),
                )
                self.assertEqual(
                    len(reserved[_records.REPORT_HANDOFF].get(_SETTLED_UNDER)),
                    widest,
                )


class BoundedRecordTest(unittest.TestCase):
    """A record describing a publication this build could not make is refused.

    And refused for what refuses it: the record's own reading, or the room,
    named by the comment that came out too large.
    """

    def test_an_unsettleable_record_is_refused(self) -> None:
        # The settling write happens AFTER the report is posted, so a record
        # accepted at the ceiling and settled past it would leave a published
        # comment, a record still claiming it is owed, and a retry that fails
        # identically for the rest of the issue's life.
        #
        # The fixture owes both groups on purpose. A settlement is not the two
        # records alone: it advances the watermarks the run consumed, closes
        # the round and bookmarks its route spent, and records the comment the
        # published report lands as, and every one of those lands on this same
        # comment -- so a transaction that owes bookkeeping settles LARGER than
        # the pending record it drops even where the report text is the bigger
        # half. The receipt the publication gate writes lands on it too, which
        # is why the room a record needs is more than the record itself.
        measured = PinnedState()
        _record_state.record_pending_report(measured, support.PUBLISHED)
        recorded = measured.get(_records.PENDING_REPORT)
        # Crowd the comment to exactly what the pending record itself needs, so
        # the only room left to refuse on is the settling write's.
        room = _pinned_wire_format.MAX_PINNED_BODY - len(_pinned_wire_format.pinned_state_body({
            _FILLER: "", _records.PENDING_REPORT: recorded,
        }))
        crowded = PinnedState(state_data={_FILLER: _CROWDING * room})

        self.assertEqual(
            _record_state.stage_pending_report(crowded, support.PUBLISHED),
            _room.CommentOverflow(
                write=_room.MeasuredWrite.SETTLEMENT,
                later=_room.LaterWrites(),
                size=len(_pinned_wire_format.pinned_state_body(
                    _record_state.settled_payload(crowded, support.PUBLISHED),
                )),
                limit=_pinned_wire_format.MAX_PINNED_BODY,
            ),
        )
        self.assertFalse(_record_state.carries_pending_report(crowded))
        # The record itself fitted exactly: it is the room settlement needs
        # that this refusal is about.
        self.assertEqual(
            len(_pinned_wire_format.pinned_state_body({
                **crowded.state_data, _records.PENDING_REPORT: recorded,
            })),
            _pinned_wire_format.MAX_PINNED_BODY,
        )
        # And the bookkeeping is part of that room: the same transaction owing
        # none of it is accepted where this one was refused, once the writes
        # that follow a record -- the comment-id entry the publication road
        # adds, and the receipt the publication gate writes -- are allowed for
        # beside it.
        self.assertTrue(_record_state.record_pending_report(
            PinnedState(state_data={_FILLER: _CROWDING * (room - _RESERVED)}),
            replace(support.PUBLISHED, watermarks=(), spends=()),
        ))

    def test_an_unreadable_record_is_not_written(self) -> None:
        # Size is only one of the ways a transaction can be unpublishable.
        # Written anyway, every one of these reads back as damage on the very
        # next tick -- and the issue parks for a record this process itself
        # produced. The locationless verification is the one a CALLER can
        # construct by leaving a field at its default, so the refusal has to be
        # returned rather than raised out of the middle of the write. The two
        # unencodable ones would be written and read back happily and raise at
        # the digest that hashes a report or the request that carries it.
        # Each is refused for its reading's own reason: a report too long or
        # quoting a receipt is named as that, and everything else is an
        # invalid record. Offered a comment with no room left at all, none of
        # them is refused for the room, which would make none of them
        # recordable.
        for unwritable, refused, refusal in (
            (_published(report=_OVERSIZED), "text", _REFUSAL.REPORT_TOO_LONG),
            (
                _published(report=support.QUOTED_RECEIPTS[0][1]),
                "quoted receipt",
                _REFUSAL.RESERVED_RECEIPT,
            ),
            (_published(report_revision=_BEYOND_RECORDED), "revision", _REFUSAL.INVALID_RECORD),
            (_published(report=support.LONE_SURROGATE), "unencodable report", _REFUSAL.INVALID_RECORD),
            (_published(subject=replace(
                support.SUBJECT, branch=support.LONE_SURROGATE,
            )), "unencodable branch", _REFUSAL.INVALID_RECORD),
            (
                _verified(location=_pull_request_reports.ReportLocation(support.PR_NUMBER + 1)),
                "elsewhere",
                _REFUSAL.INVALID_RECORD,
            ),
            (_verified(location=None), "unplaced", _REFUSAL.INVALID_RECORD),
        ):
            with self.subTest(refused=refused):
                state = PinnedState(state_data={_FILLER: _CROWDING * _pinned_wire_format.MAX_PINNED_BODY})
                found = dict(state.state_data)

                self.assertIs(
                    _record_state.stage_pending_report(state, unwritable),
                    refusal,
                )
                self.assertEqual(state.state_data, found)

    def test_an_unfittable_record_is_not_written(self) -> None:
        half = _pinned_wire_format.MAX_PINNED_BODY // 2
        state = PinnedState(state_data={_FILLER: _CROWDING * half})
        oversized = _records.PendingReport(
            receipt=support.RECEIPT,
            subject=support.SUBJECT,
            report_revision=1,
            mode=_records.ReportMode.PUBLISH,
            route=WorkflowLabel.VALIDATING,
            report="z" * half,
        )

        self.assertEqual(
            _record_state.stage_pending_report(state, oversized),
            _room.CommentOverflow(
                write=_room.MeasuredWrite.RECORD,
                later=_room.LaterWrites(),
                size=len(_pinned_wire_format.pinned_state_body({
                    **state.state_data,
                    _records.PENDING_REPORT: support.recorded(oversized),
                })),
                limit=_pinned_wire_format.MAX_PINNED_BODY,
            ),
        )
        self.assertFalse(_record_state.carries_pending_report(state))

    def test_the_receipt_s_settlement_is_named(self) -> None:
        # The settlement fits the comment as it stands and not beside the
        # receipt the publication gate writes when it pushes. What refuses the
        # record is that settlement, and the refusal says so -- in the world
        # carrying the receipt, since that is room the gate spends rather than
        # anything the record or its report takes.
        bare = PinnedState(state_data={_FILLER: ""})
        room = _pinned_wire_format.MAX_PINNED_BODY - len(_pinned_wire_format.pinned_state_body(
            _record_state.settled_payload(bare, support.PUBLISHED),
        ))
        crowded = PinnedState(state_data={_FILLER: _CROWDING * room})
        pushed = _room.with_later_writes(crowded, receipt=True)

        self.assertTrue(_record_state.fits_the_comment(
            _record_state.settled_payload(crowded, support.PUBLISHED),
        ))
        self.assertEqual(
            _record_state.stage_pending_report(crowded, support.PUBLISHED),
            _room.CommentOverflow(
                write=_room.MeasuredWrite.SETTLEMENT,
                later=_room.LaterWrites(receipt=True),
                size=len(_pinned_wire_format.pinned_state_body(
                    _record_state.settled_payload(pushed, support.PUBLISHED),
                )),
                limit=_pinned_wire_format.MAX_PINNED_BODY,
            ),
        )
        self.assertFalse(_record_state.carries_pending_report(crowded))

    def test_an_unbuildable_settlement_is_invalid(self) -> None:
        # A settlement whose own records refuse what this transaction hands
        # them is one nothing measured, so the record is refused as invalid
        # -- here on a comment too full for the record as well, whose room
        # would otherwise be the answer. Nothing a caller passes reaches that
        # refusal, so the handoff's writer is stubbed refusing on its owner.
        full = {_FILLER: _CROWDING * _pinned_wire_format.MAX_PINNED_BODY}
        state = PinnedState(state_data=dict(full))

        with patch.object(_settlement, _HANDOFF_WRITER, return_value=False):
            refused = _record_state.stage_pending_report(state, support.PUBLISHED)

        self.assertIs(refused, _REFUSAL.INVALID_RECORD)
        self.assertEqual(state.state_data, full)

    def test_a_refusal_keeps_every_record(self) -> None:
        # Whatever refuses a later transaction -- its report, its record, or
        # the room -- writes nothing, so the transaction still outstanding and
        # the settled pair beside it are what the comment carries afterwards,
        # and the boolean writer is refused wherever the structured one is.
        for refused, later in (
            ("quoted receipt", _published(
                receipt=_LATER_RECEIPT, report=support.QUOTED_RECEIPTS[0][1],
            )),
            ("past the ceiling", _published(receipt=_LATER_RECEIPT, report=_OVERSIZED)),
            ("unrecordable revision", _published(
                receipt=_LATER_RECEIPT, report_revision=_BEYOND_RECORDED,
            )),
            ("no room", _published(
                receipt=_LATER_RECEIPT, report_revision=support.REVISION + 1,
            )),
        ):
            with self.subTest(refused=refused):
                state = self._full_comment()
                found = dict(state.state_data)

                self.assertIsNotNone(_record_state.stage_pending_report(state, later))
                self.assertFalse(_record_state.record_pending_report(state, later))

                self.assertEqual(state.state_data, found)
                self.assertEqual(support.reads_back(state), support.PUBLISHED)

    def _full_comment(self) -> PinnedState:
        """One comment carrying every report record and no room beside them."""
        state = PinnedState(state_data={_FILLER: ""})
        _settlement.record_current_report(state, support.CURRENT)
        _settlement.record_handoff(state, support.HANDOFF)
        _record_state.record_pending_report(state, support.PUBLISHED)
        room = _pinned_wire_format.MAX_PINNED_BODY - len(_pinned_wire_format.pinned_state_body(state.state_data))
        state.set(_FILLER, _CROWDING * room)
        return state


class ReportRefusalTest(unittest.TestCase):
    """A report its author can correct is refused for the reason it can correct.

    Both records carrying a report read it through one owner, so each case
    asks both: the transaction bound to a pull request, and the delivered
    report a run left before there was one.
    """

    def test_a_quoted_receipt_is_named(self) -> None:
        # A thread is searched for receipts by substring in the raw body, so
        # no Markdown around one hides it from that search: a report quoting
        # one would read as the step it names. Each of these is inside the
        # budget the prompt teaches, and is refused for its receipt rather
        # than as a report too large to record.
        for quoted, report in support.QUOTED_RECEIPTS:
            with self.subTest(quoted=quoted):
                self.assertLess(
                    len(report), _prompt_notes._DEVELOPER_REPORT_CHAR_BUDGET,
                )
                self._names(report, _REFUSAL.RESERVED_RECEIPT)

    def test_a_report_past_the_ceiling_is_named(self) -> None:
        self._names(_OVERSIZED, _REFUSAL.REPORT_TOO_LONG)

    def test_a_receipt_described_in_prose_reads(self) -> None:
        for described, report in support.DESCRIBED_RECEIPTS:
            with self.subTest(described=described):
                pending = _published(report=report)
                delivered = replace(delivery_support.DELIVERED, report=report)

                self.assertEqual(
                    _reading.pending_or_refusal(support.recorded(pending)),
                    pending,
                )
                self.assertEqual(
                    _reading.delivered_or_refusal(
                        delivery_support.delivered_object(delivered),
                    ),
                    delivered,
                )

    def test_one_text_earns_one_refusal(self) -> None:
        # What is not a report is invalid whatever it quotes, since no rewrite
        # of its content makes it one; a text earning both content refusals is
        # named by its receipt.
        quoted = support.QUOTED_RECEIPTS[0][1]
        for shape, report, refusal in (
            ("unencodable", f"{quoted}{support.LONE_SURROGATE}", _REFUSAL.INVALID_RECORD),
            ("oversized", f"{quoted}{_OVERSIZED}", _REFUSAL.RESERVED_RECEIPT),
        ):
            with self.subTest(shape=shape):
                self._names(report, refusal)

    def _names(self, report: str, refusal: _record_values.RecordRefusal) -> None:
        """Both records carrying this report read as none, and say why."""
        state = support.damaged(support.PUBLISHED, report=report)
        delivered = delivery_support.delivered_object() | {"report": report}

        self.assertTrue(_record_state.carries_pending_report(state))
        self.assertIsNone(support.reads_back(state))
        self.assertIs(support.refusal_of(state), refusal)
        self.assertIsNone(_reading.delivered_from(delivered))
        self.assertIs(_reading.delivered_or_refusal(delivered), refusal)


if __name__ == "__main__":
    unittest.main()
