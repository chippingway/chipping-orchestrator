# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The pending transaction's round trip through the pinned comment.

The record goes down BEFORE the report it carries is published, which is the
whole of what makes the publication recoverable: a process that dies anywhere
after this write comes back to a transaction naming what it was doing, and one
that dies before it comes back to an issue that simply has not started.

Whether the CODE that report is about is out by then belongs to whoever writes
the record, and this owner admits both. A transaction bound from a report a run
already delivered is recorded once a pull request carries the code, because a
subject cannot name a pull request that does not exist yet. One recorded ahead
of the push is the other road, and it is the reason the code-publication receipt
is reserved below: that gate writes onto this same comment between such a record
and its settlement.

`carries` and `read` answer different questions and both are needed. A reader
deciding what a transaction MEANS reads it fail-closed, so a record nothing can
act on comes back as no record -- which is right there and exactly wrong for the
guard asking whether this issue CLAIMS one: an issue that recorded nothing and
one whose record a hand edit truncated are the same absence to the first and
opposite answers to the second. A caller settling a transaction asks both, so a
damaged record holds the tick rather than reading as an issue with nothing
outstanding.

What that comment has to carry is measured over the whole window the record is
outstanding for, not over the comment as it stands. A transaction can be
recorded before the commit it reports on is pushed, and the publication gate
behind the reconciliation writes a receipt onto this same comment when it
pushes -- so the receipt is reserved here as well as the settlement, and a
record is accepted only where both of the writes that follow it still fit.

The write is refused rather than truncated when the record would not fit the
comment. A transaction is worth exactly what a later tick can read back, and a
half-written one is the shape this owner exists to refuse -- so a report too
large to record is one this workflow will not accept the transaction for at all,
and the caller hears that where it can still do something about it.

And it hears WHY. A record its own reading refuses -- a report quoting a
receipt marker, one past its ceiling, a member no reader would hand back -- is
refused for that reading, and only a record that reads and does not fit is
refused for the room, by the `report_record_room` overflow naming the comment
that came out too large. The two are corrected by different things, so neither
is reported as the other; the boolean writer beside the structured one answers
only whether, for the callers that act on nothing more.

That measurement is offered to the publication as well as taken at acceptance,
because a record that defers lets the routes behind the guard run and every one
of them writes to this same comment. What was reserved can be spent by work
entitled to spend it, so the room is proved again on the tick that would use it
-- before the report is posted, while a refusal still costs nothing, over the
candidate the settlement's guarded commit would send (`report_settling`).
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

# The two values a settlement will hold that this transaction cannot yet name:
# the digest the published text will hash to, and the comment id GitHub will
# answer the post with -- which is recorded twice, once as the report's exact
# location and once in the comment-id ledger. Measured at their widest -- a
# whole digest, and the ceiling every recorded number is already held to -- so
# the settlement sized here is never smaller than the one that actually happens.
_WIDEST_DIGEST = "f" * max(_formats.DIGEST_LENGTHS)

_WIDEST_IDENTITY = MAX_RECORDED_NUMBER

_INVALID = RecordRefusal.INVALID_RECORD

# The widest label a settlement can record itself under. WHICH label that is
# depends on where the issue has got to by the time the write lands, which is a
# question no record can answer for itself -- so the reservation takes the
# longest spelling the vocabulary has, and the member that actually lands can
# only be narrower. Left out of the reservation entirely, a transaction
# accepted at the ceiling settles past it: the report is posted and the write
# that has to record it fails, identically, for the rest of the issue's life.
_WIDEST_LABEL = max(WorkflowLabel, key=lambda label: len(str(label)))


def carries_pending_report(state: _pinned_state.PinnedState) -> bool:
    """Whether this issue CLAIMS a transaction, whatever the record holds.

    Presence rather than meaning. The reader below answers None for a record
    it cannot act on and for an issue that has none, and those are the two
    answers a guard may never confuse: one is an issue with nothing to do and
    the other is an issue whose outstanding publication nobody can describe.

    `null` is an absence rather than a claim, and it has to be, because that is
    exactly what a SETTLED transaction leaves: the drop writes the key rather
    than removing it, so a key tested for its presence alone would read every
    issue that has ever published a report as one whose record is damaged --
    and park it, on the very next tick, for a transaction it had just finished.
    A payload that is there and is not an object is the real claim this tells
    apart: an array, a number, a truncated write, a hand edit.
    """
    if not state.carries(_records.PENDING_REPORT):
        return False
    return state.get(_records.PENDING_REPORT) is not None


def read_pending_report(
    state: _pinned_state.PinnedState,
) -> _records.PendingReport | None:
    """Return the transaction this issue has outstanding, or None for none.

    None covers both an issue that recorded nothing and a record this build
    cannot act on -- an older binary's spelling, a hand edit, a member that
    will not type. `carries_pending_report` beside this is what tells them
    apart.
    """
    recorded = state.get(_records.PENDING_REPORT)
    if not isinstance(recorded, dict):
        return None
    return _reading.pending_from(recorded)


def stage_pending_report(
    state: _pinned_state.PinnedState, pending: _records.PendingReport, *, escaped_in_full: bool = False,
) -> _room.RecordingRefusal | None:
    """Stage one transaction onto the pinned state, or say why it is refused.

    None is staged. Nothing is written on a refusal, so the caller's state is
    exactly as it was found, every record it already carried included -- and
    the refusal says which of two kinds it was, because they are cleared by
    different things. A record this owner's own reader would not hand back
    identically is refused with that reading's `RecordRefusal`; a record that
    reads and does not fit is refused with the `CommentOverflow` naming the
    comment that came out too large.

    The fit is measured against what the write would actually produce rather
    than against the report's own length: the record shares the comment with
    everything else this issue has recorded, and the caller is about to publish
    on the strength of a record that has to be readable afterwards.

    The write that will SETTLE this transaction is measured here too, because
    it happens after the report is on the thread. A record accepted at the
    ceiling and settled past it would leave a published comment, a record still
    claiming it is owed, and a retry that fails identically for the rest of the
    issue's life. It is measured rather than allowed for, so a field either
    settled record grows moves this refusal with it instead of quietly eating a
    margin nobody rechecks.

    The reading is asked first. Size is only one of the ways a transaction can
    be unpublishable: a report past `MAX_REPORT_TEXT`, one quoting a receipt
    marker, a branch with whitespace in it, a verification whose location sits
    on another pull request or that carries none at all. Written anyway, every
    one of those reads back as damage on the very next tick -- and the issue
    parks for a record this process itself produced. Refused here, the caller
    hears it while the run that wrote the report is still there to be told, and
    hears it as the report's own refusal rather than as a comment too full: a
    report past its ceiling is not the comment's room, and no room makes a
    quoted receipt publishable. A settlement that cannot even be BUILT is the
    same kind of answer -- the settled records refusing what this transaction
    hands them -- so it is an invalid record, never an overflow.

    Both measurements are taken over a comment that already carries the
    CODE-PUBLICATION RECEIPT this transaction is waiting for, because a record
    may be written before the commit it reports on is pushed. The evidence
    behind it then stands down to the publication gate, and that gate WRITES:
    the commit it put on the remote, the head that push replaced, and the pull
    request it went onto. That write lands between this record and the
    settlement, on this same comment -- so a record accepted without room for
    it leaves the gate's own write refused, or the settlement refused after the
    report is already on the thread, and either way a transaction retrying
    identically for the rest of the issue's life.

    It is reserved whether or not the commit is published already, since a
    record cannot know which and a later push onto the same commit rewrites the
    head it replaced in any case. Written through the gate's own owner, at the
    widest every member of that receipt can be recorded at: a record cannot
    know the head a push will replace, and holding the other two to this
    transaction's own values would model a receipt NARROWER than one the gate
    could write for a commit somebody pushed past it.

    BOTH worlds are measured, this comment as it stands and the same comment
    carrying that widest receipt, because neither is wider than the other in
    every field. The reservation REPLACES what is there -- so against a receipt
    already recorded under a wider spelling than any writer here produces, the
    reserved world is the smaller of the two, and measuring it alone would
    accept a record whose own write is past the ceiling the moment it lands.
    Measuring both is what makes the answer "this record fits whatever happens
    next", rather than "it fits one of the things that might" -- and the
    overflow names the first that does not: the record's own write or its
    settlement, over the comment with or without that receipt.

    The caller owns the write, as every stage-facing writer here does. The
    binding a delivered report becomes lands it through the report domain's
    guarded commit (`report_commits`), and asks this again of the candidate
    that commit sends, so the room it measures is the room of the comment it
    lands on; the record rides whatever else the tick staged there.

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

    `stage_pending_report` with its reason dropped, for every caller that acts
    on whether the record was staged and on nothing about why.
    """
    return stage_pending_report(state, pending) is None


def fits_the_comment(staged: dict, *, escaped_in_full: bool = False) -> bool:
    """Whether the comment one staged payload writes is one GitHub accepts.

    Public because the settlement's preparation asks it of `settled_payload`
    below on the tick it would settle (`report_settling`), not only here on the
    tick the record was accepted.
    It is also the one test an overflow is built behind, so a refusal never
    reports a comment this would have accepted. `escaped_in_full` measures the
    comment with every terminator escaped, never the unescaped rendering the
    writer falls back to past the ceiling (`pinned_state_body`).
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

    Public because it is asked twice about the same transaction: here, when the
    record is accepted, and again on the tick that would settle it, of the very
    candidate the settlement's guarded commit is prepared as over the comment
    read afresh (`report_settling`). A transaction that cannot complete stands
    down on purpose, so
    the routes behind the guard run -- and a park taken, a notice recorded, a
    ledger entry added, a watermark advanced all write to this same comment.
    What was reserved can be spent by work entitled to spend it, so the room
    the first answer proved is not the room the settlement has.

    The WHOLE settlement, not only its two records: a completion also advances
    the watermarks the run consumed and closes the round and bookmarks its
    route spent, and every one of those lands on this same comment. Counted
    short, a transaction is accepted at the ceiling and settles past it -- the
    one failure this measurement exists to prevent.

    Built through the owners that perform that write rather than spelled again
    here, because what is being measured is that write and not a second
    description of it: a field added there has to move this measurement, and
    one this owner copied could not.

    Widest at the three values a settlement does not know yet -- the digest the
    published text will hash to, the comment id the post will answer with, and
    the workflow label the issue will be carrying when the write lands -- so the
    size measured is an upper bound on the one that actually lands.

    The comment-id LEDGER grows on the same road and is reserved here for the
    same reason, which is the one piece of the settling write that does not
    happen in the settlement itself: publishing the report records the comment
    it landed as, so that a later drift hash and every feedback scan pass over
    this orchestrator's own text instead of reading it back as a human's. That
    entry lands between this measurement and the settlement, so a transaction
    accepted at the ceiling without it settles past the ceiling -- and the
    write that fails then fails after the report is already on the thread, and
    goes on failing identically for the rest of the issue's life.

    Reserved only under PUBLISH, which is the only mode that posts, and through
    the ledger's own owner rather than as a second guess at what an entry
    costs, so the reservation moves with that owner's cap and eviction. What
    the owner is handed is the width this domain records an id at; which id it
    reserves at that width is the ledger's own to choose, because its writer is
    idempotent and one it already holds would reserve nothing while the real
    publication went on to add an entry of its own.

    The reviewer the settled report is handed to writes onto this comment as
    well -- its spec and the subject it was handed, before it spawns; the run
    charge its launch takes; its session and return time; and the subject an
    approval covers -- so every one of those is reserved here too, each at its
    widest, through the validating stage's own writers
    (`stages/validating/review_records.py`). Left out, a report accepted at
    the ceiling is followed by a reviewer launch whose charge GitHub refuses
    on every tick, or by an approval refused after the reviewer it cost has
    run.

    The fixing HAND-BACK is the other write of that kind, and it is reserved
    the same way and for the same reason. A settlement whose record froze the
    fixing mark cannot move a label, so the round it closed is handed back by
    the tick behind it -- and that write stamps the transaction it closed on,
    onto the comment this settlement leaves. Unreserved, a transaction is
    accepted at the ceiling, settles, raises the mark, and then the hand-back
    is the write GitHub refuses: the mark stays raised, the relabel is never
    taken, and every later tick fails in exactly the same place. Only where
    these spends RAISE the mark, since no other route writes it and a road
    charged for a write it never makes is one refused for room nothing was
    going to take. Through that stage's own owner, so a member added there
    moves this reservation with it.

    `current` and `handoff` are the two records of a settlement whose report
    is already posted, measured as they will land rather than at their widest
    -- and with the comment-id entry that post left already on `state`, so no
    second one is reserved. That is the measurement the settlement's own
    commit is held to over its final candidate (`report_settling`): another
    road can fill the comment while the report is posted, and a settlement
    that still fits there may leave no room for the reviewer round or the
    fixing hand-back behind it, which GitHub would then refuse. Measured this
    way, it is never more than the widest one asked before the post over the
    same comment.

    None where either settled write refuses the record this transaction would
    hand it, which is a transaction with no settlement to measure at all. The
    values here are the pending record's own, already proved by the reader
    above, so nothing a caller can pass reaches that answer today -- it is
    there because a measurement that quietly skipped a write it could not make
    would report a settlement smaller than the one that has to happen. Nothing
    was measured on that road, so the acceptance above refuses it as an
    invalid record rather than as a settlement too large to fit.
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
    """Drop the transaction, settled or superseded.

    Written as an absence rather than removed, which is what every other
    cleared group here does: the key stays on the comment holding `null`, and
    both readers above answer for that exactly as they answer for an issue
    that never had one.
    """
    state.set(_records.PENDING_REPORT, None)
