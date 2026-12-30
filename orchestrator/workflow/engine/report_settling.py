# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one guarded commit a finished developer report settles in, and its measurement before the post.

It lands through this domain's guarded commit (`report_commits`) over the
comment read afresh. It owns what a finished transaction writes (`_SETTLES` and
the pairs its record froze) and is decided on what the tick read (`_DECIDED_ON`)
and on the publication the evidence was proved against.

The same commit is PREPARED before anything is posted (`prepares`) and landed
behind the post and the re-reads (`lands`), each time held to the room the
writes behind it need (`report_record_state.settled_payload`). Why it is one
commit, why the room is asked twice, and what each refusal leaves are in
`docs/state-machine.md#pinned-state` ("Pinned state" and "The developer-report
transaction").
"""
from __future__ import annotations

import logging
from functools import partial

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_commits as _commits,
    report_consumed_values as _consumed,
    report_delivery as _delivery,
    report_record_state as _record_state,
    report_records as _records,
    report_settlement_state as _settlement,
)
from orchestrator.workflow.engine.completion_state import escapes_in_full
from orchestrator.workflow.engine.pinned_commit_models import CommitOutcome, CommitStatus

log = logging.getLogger("orchestrator.workflow")

# What a settlement may write, beside the pairs its own record froze: the two
# settled records, the drop of the pending one, the fixing mark it replaces,
# the debt and the review budget beside it, and the undeliverable-report park
# where that park is this domain's.
_SETTLES = frozenset((
    _records.CURRENT_REPORT, _records.REPORT_HANDOFF, _records.PENDING_REPORT,
    _records.SETTLED_ROUND, _delivery.OWED_REPORT, _delivery.OWED_ROUND_RESET,
    _pinned_keys.PARK_REASON, _pinned_keys.AWAITING_HUMAN,
))

# What a settlement is decided on, beside the publication: every report record,
# the handoff a replay is recognized by, and the debt, the park and the work no
# report describes that decide what it retires.
_DECIDED_ON = _commits.REPORT_RECORDS | {
    _records.REPORT_HANDOFF, _delivery.OWED_REPORT, _delivery.OWED_ROUND_RESET,
    _delivery.UNREPORTED_WORK, _pinned_keys.PARK_REASON,
}

# What the measurement answers for a settlement it cannot build, or one that
# leaves no room for the writes behind it.
_CROWDED = "the settlement and the writes behind it do not fit the comment"


def prepares(commit: _commits.ReportCommit, pending: _records.PendingReport) -> bool:
    """Whether `pending`'s settlement would land over the comment as it stands, posting nothing either way.

    Asked before the report is posted or verified, so a refusal leaves the thread
    and the comment as they were, with the transaction still owed. Whether it
    withholds the tick's state is `ReportCommit.withholds`'s to say.
    """
    staged = commit.staging()
    _settles_what_was_owed(staged, pending)
    measured = _settling(pending).admitting(partial(_follows, pending))
    prepared = commit.prepares(staged, measured)
    if prepared.status is CommitStatus.PREPARED:
        return True
    if prepared.refusal in _commits._ROOM:
        log.error(
            "issue=#%d cannot settle developer report revision %d on PR #%d "
            "without writing a pinned comment past what GitHub accepts; "
            "posting nothing with the report still owed",
            commit.issue.number, pending.report_revision, pending.subject.pr_number,
        )
        return False
    log.warning(
        "issue=#%d cannot settle developer report revision %d on PR #%d over "
        "its pinned comment as it stands (%s); posting nothing with the report "
        "still owed", commit.issue.number, pending.report_revision,
        pending.subject.pr_number, prepared.refusal.value,
    )
    return False


def lands(
    commit: _commits.ReportCommit,
    pending: _records.PendingReport,
    handoff: _records.ReportHandoff,
    current: _records.CurrentReport,
) -> bool:
    """Settle `pending` as `current` and `handoff` in one guarded commit; True holds the tick.

    A settlement whose own records this build will not store is refused before
    anything is read or written, and holds the tick. The commit is held to the
    room the writes behind it need, measured over the very candidate it sends
    with these two records as they land (`_follows`).

    A commit that did not land, or was never confirmed, holds the tick wherever
    it withholds the tick's state (`ReportCommit.withholds`). False is a
    settlement that landed, or one that left that state to be written.
    """
    staged = commit.staging()
    stored = _settlement.record_current_report(staged, current) and (
        _settlement.record_handoff(staged, handoff)
    )
    if not stored:
        log.error(
            "issue=#%d published developer report revision %d on PR #%d and "
            "settles into a record this build will not store; holding the "
            "tick with the transaction still owed",
            commit.issue.number, pending.report_revision, pending.subject.pr_number,
        )
        return True
    _settles_what_was_owed(staged, pending)
    landed = commit.lands(staged, _settling(pending).admitting(
        partial(_follows, pending, current=current, handoff=handoff),
    ))
    if isinstance(landed, CommitOutcome) and landed.status is CommitStatus.COMMITTED:
        log.info(
            "issue=#%d settled developer report revision %d on PR #%d",
            commit.issue.number, pending.report_revision, pending.subject.pr_number,
        )
        return False
    # The check's own refusal comes back as it answered; the commit's as its outcome.
    refused = (landed.refusal or landed.status).value if isinstance(landed, CommitOutcome) else landed
    log.error(
        "issue=#%d published developer report revision %d on PR #%d and did "
        "not settle it over its pinned comment (%s); leaving it owed",
        commit.issue.number, pending.report_revision, pending.subject.pr_number,
        refused,
    )
    return commit.state.withheld


def _settling(pending: _records.PendingReport) -> _commits.ReportWrite:
    """The write that settles `pending`: what every settlement owns, and the pairs this record froze."""
    frozen = {field for field, _ in (*pending.watermarks, *pending.spends)}
    return _commits.ReportWrite(
        owned=_SETTLES | frozen, decided_on=_DECIDED_ON,
    ).on_the_publication()


def _follows(
    pending: _records.PendingReport,
    candidate: PinnedState,
    current: _records.CurrentReport | None = None,
    handoff: _records.ReportHandoff | None = None,
) -> str | None:
    """None where `candidate` holds the settlement and the writes measured behind it; why not, otherwise.

    Measured by `report_record_state.settled_payload`, with the settled records
    at their widest before the post and as `current` and `handoff` land at the
    commit. A report a captured completion was handed off as was accepted
    escaped in full, and is settled that way (`completion_state.escapes_in_full`).
    """
    settled = _record_state.settled_payload(candidate, pending, current, handoff)
    escaped_in_full = escapes_in_full(candidate, pending.receipt)
    if settled is not None and _record_state.fits_the_comment(settled, escaped_in_full=escaped_in_full):
        return None
    return _CROWDED


def _settles_what_was_owed(
    state: PinnedState, pending: _records.PendingReport,
) -> None:
    """Stage everything a finished transaction owes besides its two records.

    The watermarks, the bookkeeping its route closes, and the drop of the
    record are this run's own, and are applied whatever else stands. The debt,
    the fresh review budget beside it, and the park -- only where it is this
    domain's undeliverable-report one -- are retired only while the issue
    records no work nobody has described (`UNREPORTED_WORK`).

    Each of those is retired only where it stands, because a null this
    comment did not already carry is bytes the record reserved nothing for:
    the ceiling is measured before a transaction is accepted, and a
    settlement that grows the comment is one the measurement did not model.
    """
    _consumed.advance_consumed(state, pending.watermarks)
    # The settled-round mark is REPLACED by this write, never merely left:
    # retired first and re-raised below wherever this record's own spends carry
    # it. A mark an EARLIER settlement raised would otherwise be correlated
    # against this handoff, and a manual relabel back onto `fixing` be bounced
    # to the reviewer with the feedback it was moved there for unscanned. No
    # key is added where none was, so the reservation that replays the record's
    # own pairs still bounds this.
    if state.get(_records.SETTLED_ROUND) is not None:
        state.set(_records.SETTLED_ROUND, None)
    _consumed.close_bookkeeping(state, pending.spends)
    _record_state.clear_pending_report(state)
    if state.get(_delivery.UNREPORTED_WORK):
        return
    for owing in (_delivery.OWED_REPORT, _delivery.OWED_ROUND_RESET):
        if state.get(owing):
            state.set(owing, None)
    if state.get(_pinned_keys.PARK_REASON) != _delivery.UNDELIVERABLE_REPORT:
        return
    state.clear_park()
