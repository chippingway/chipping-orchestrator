# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a returned reviewer's verdict is staged, handed over, and dropped, before anything is done with it.

This owner is the record's measurement and its writers; its shape and its reader are
`workflow/engine/review_verdict_records`'s. A verdict is finished from the record rather than from a second reviewer,
which could say something else about the same subject. Which write puts it down is in
`docs/state-machine.md#pinned-state` ("Pinned state").

The record is additive and fail-closed: an issue without it has no verdict
waiting, and one in any shape its reader refuses is no verdict anybody may
act on, so a fresh reviewer is handed the subject as it stands -- which is why
`records_the_verdict` stages nothing the reader would refuse. It is measured
before it is staged -- a change request's feedback is the reviewer's own words
and has no bound -- and a comment with no room for it goes without the record
rather than past what GitHub accepts.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    report_record_state as _report_record_state,
    review_verdict_records as _verdict_records,
    run_ledger as _run_ledger,
    run_ledger_values as _run_ledger_values,
    verification_record_state as _record_state,
    verification_records as _records,
)
from orchestrator.workflow.stages.validating import review_records as _review_records

# What `drops_the_verdict` drops where its caller names no verdict it holds.
_WHICHEVER = object()


def read_returned_verdict(state: PinnedState) -> _verdict_records.ReturnedVerdict | None:
    """The verdict this issue has waiting, or None for none readable."""
    return _verdict_records.ReturnedVerdict.read(state.get(_pinned_keys.REVIEW_RETURNED_VERDICT))


def fits_beside(
    state: PinnedState, returned: _verdict_records.ReturnedVerdict, pending: _records.PendingEvidence | None,
) -> bool:
    """Whether `state` has room for `returned` at its handoff, and for `pending` recorded and settled beside it.

    The transaction is measured here whichever way its record is accepted:
    an identical retry of the one `state` already carries is accepted
    without being measured again, and the comment may have filled since.
    """
    reserved = at_its_handoff(state, returned)
    if pending is None:
        return _report_record_state.fits_the_comment(reserved.state_data)
    if not _record_state.record_pending_evidence(reserved, pending):
        return False
    settled = _record_state.settled_payload(reserved, pending)
    if settled is None:
        return False
    reserved_fits = _report_record_state.fits_the_comment(reserved.state_data)
    return reserved_fits and _report_record_state.fits_the_comment(settled)


def at_its_handoff(state: PinnedState, returned: _verdict_records.ReturnedVerdict) -> PinnedState:
    """A copy of `state` carrying `returned` as the widest write it is part of; never written.

    A change request goes down again as handed -- at an agent-run count,
    beside the anchor of the feedback it posted, which the comment's ledger
    records too -- and is still pinned when the developer's launch charges
    the run ledger and then starts, composed over that very comment, the
    start recording the count the launch is owed at. So each is reserved at
    the widest a recorded number or fingerprint is spelled, the charge and
    its start through the ledger's own writers, measured as the start
    leaves them. A request already handed
    names its post -- measured as the handoff's own commit, staged behind
    that post -- so the ledger records that very id rather than reserving
    one more: the entry the commit lands, once, and no wider, so the
    commit asks no more room than its preparation before the post did. An
    approval is never handed, and is measured as it is.
    """
    reserved = PinnedState(comment_id=state.comment_id, state_data=dict(state.state_data))
    written = returned
    if returned.verdict == _verdict_records.CHANGES_REQUESTED:
        widest = _pinned_values.MAX_RECORDED_NUMBER
        written = replace(returned, handed=widest, anchor=widest)
        reserved.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, widest)
        if returned.anchor is None:
            _comments._reserve_comment_slot(reserved, widest)
        else:
            _comments._track_orchestrator_comment(reserved, returned.anchor)
        # The charge adds one to the count it finds.
        reserved.set(_run_ledger_values.AGENT_RUNS_USED, widest - 1)
        _run_ledger._reserve_run(reserved, _review_records._WIDEST_FINGERPRINT)
        _run_ledger._start_reserved_run(reserved, widest)
    reserved.set(_pinned_keys.REVIEW_RETURNED_VERDICT, written.recorded())
    return reserved


def records_the_verdict(
    state: PinnedState,
    returned: _verdict_records.ReturnedVerdict,
    pending: _records.PendingEvidence | None = None,
) -> bool:
    """Stage `returned` and the transaction `pending` it claims where they fit; False, untouched, where not.

    Refused outright unless the record reads back as `returned` exactly
    (`ReturnedVerdict.reads_back`) and unless `pending` is exactly what the
    verdict claims
    (`ReturnedVerdict.claims_exactly`) -- and where it is a handoff beside no
    post, which reads only as a handoff wrote it before it anchored its post
    and whose launch is held for good. Measured at the verdict's handoff,
    and the transaction over that -- its own record and the write that
    settles it (`fits_beside`) -- since GitHub would refuse a
    settlement or a handoff past what one comment holds. The caller writes.
    """
    staged = returned.reads_back() and returned.claims_exactly(pending)
    staged = staged and (returned.handed is None or returned.anchor is not None)
    if not (staged and fits_beside(state, returned, pending)):
        return False
    if pending is not None and not _record_state.record_pending_evidence(state, pending):
        return False
    state.set(_pinned_keys.REVIEW_RETURNED_VERDICT, returned.recorded())
    return True


def hands_off(state: PinnedState, runs_used: int, anchor: int) -> None:
    """Stage the waiting verdict as handed to `workflow:fixing` at `runs_used`, behind the feedback posted as `anchor`.

    The pinned replay anchor is staged with it, naming that same post. Where no
    verdict reads as waiting nothing is staged. The caller writes.
    """
    waiting = read_returned_verdict(state)
    if waiting is not None:
        handed_over = replace(waiting, handed=runs_used, anchor=anchor)
        state.set(_pinned_keys.REVIEW_RETURNED_VERDICT, handed_over.recorded())
        state.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, anchor)


def drops_the_verdict(state: PinnedState, *, only: object = _WHICHEVER) -> bool:
    """Stage the end of the verdict this issue had waiting; whether anything was staged.

    Only where the key is present, so an issue that never carried one is not
    given it. `only`, where given, is the verdict the caller holds, and the
    waiting one is dropped only where it reads as exactly that: a verdict
    another road put in its place since, carried onto `state` by a reading of
    the comment, is that road's to finish, not the caller's to drop. None
    holds no verdict and drops nothing -- not even a record no reader can
    take, which reads as none too, but is another road's all the same, or a
    hand edit's, and is left exactly as it stands. The caller writes.
    """
    if not state.carries(_pinned_keys.REVIEW_RETURNED_VERDICT) or only is None:
        return False
    if only is not _WHICHEVER and read_returned_verdict(state) != only:
        return False
    state.set(_pinned_keys.REVIEW_RETURNED_VERDICT, None)
    return True
