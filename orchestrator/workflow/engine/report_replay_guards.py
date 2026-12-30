# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a record and the settlement beside it are talking about one thing.

A receipt is one field on a comment a human can edit, so no record here is
believed on it alone: a handoff counts only beside a current report that agrees
with the transaction over what a settlement copies -- the subject, the
revision, the mode where one is named, and the content that mode records.

These readings say whether the records agree and repair nothing. The shapes
they refuse, what believing each would lose, and why a caller stops on one
rather than choosing between the records are in
`docs/state-machine.md#pinned-state` ("The developer-report transaction").
"""
from __future__ import annotations

from orchestrator.github import developer_reports as _reports
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    report_records as _records,
    report_settlement_state as _settlement,
)

# Why a transaction or the settled pair beside it cannot be acted on, in the
# words its park quotes. The sentences live here rather than beside the park,
# because what they describe is this owner's own judgement of the records.
UNREADABLE_COMPANIONS = (
    "the record of what the pull request already carries, or of the last "
    "handoff, cannot be read"
)

DISAGREEING_COMPANIONS = (
    "the report recorded as the pull request's own and the last handoff name "
    "different publications"
)

DISAGREEING_HANDOFF = (
    "a handoff under its own receipt names a different pull request, commit, "
    "revision, or report"
)

STALE_RECORD = "a newer report is already recorded for this pull request"


def damaged_companions(state: PinnedState) -> str:
    """Which way the settled pair is damaged, or "" when it is sound or not claimed.

    Two ways, told apart because they ask a human for different repairs: a pair
    CLAIMED with either record missing or unreadable, and one that reads and
    contradicts ITSELF (`companions_disagree`). Answered about the pair alone,
    with no reference to the transaction in hand or to any receipt.
    """
    if not _settlement.carries_settled_record(state):
        return ""
    current = _settlement.read_current_report(state)
    handoff = _settlement.read_handoff(state)
    if current is None or handoff is None:
        return UNREADABLE_COMPANIONS
    return DISAGREEING_COMPANIONS if companions_disagree(current, handoff) else ""


def settles_this_transaction(
    handoff: _records.ReportHandoff,
    current: _records.CurrentReport | None,
    pending: _records.PendingReport,
) -> bool:
    """Whether a handoff under this receipt is really about this transaction.

    The handoff's pull request, revision, and commit are each held to the
    transaction's, since the receipt that brought the two together is the one
    field that cannot corroborate itself. The CURRENT report has to read beside
    it, and is held to the pending record's WHOLE subject, its revision, and its
    content (`_settles_the_content`): the members a handoff cannot carry are
    ones nothing else here would catch.
    """
    if current is None:
        return False
    if current.subject != pending.subject:
        return False
    if current.report_revision != pending.report_revision:
        return False
    if not _settles_the_content(current, pending):
        return False
    return (
        handoff.pr_number == pending.subject.pr_number
        and handoff.report_revision == pending.report_revision
        and handoff.source_sha == pending.subject.source_sha
    )


def _settles_the_content(
    current: _records.CurrentReport, pending: _records.PendingReport,
) -> bool:
    """Whether the report recorded is the one THIS transaction would have left.

    The ROAD is held first, wherever the settlement names one; one naming none
    is held to the content alone. A VERIFY's location and revision both have to
    match. A PUBLISH's digest has to match and SOME comment has to be named. Why
    each is asked is "The developer-report transaction" at
    `docs/state-machine.md#pinned-state`.
    """
    if current.mode is not None and current.mode is not pending.mode:
        return False
    if pending.mode is _records.ReportMode.VERIFY:
        return (
            current.location == pending.location
            and current.content_revision == pending.content_revision
        )
    return (
        current.location.comment_id is not None
        and current.content_revision == _reports.content_digest(pending.report)
    )


def companions_disagree(
    current: _records.CurrentReport | None,
    handoff: _records.ReportHandoff | None,
) -> bool:
    """Whether the two settled records contradict each other.

    Asked of any readable pair, whatever receipt it carries: the pull request,
    the revision, and the commit, which one settlement copies into both. False
    where either is missing.
    """
    if current is None or handoff is None:
        return False
    return (
        current.subject.pr_number != handoff.pr_number
        or current.report_revision != handoff.report_revision
        or current.subject.source_sha != handoff.source_sha
    )


def supersedes_the_record(
    current: _records.CurrentReport | None, pending: _records.PendingReport,
) -> bool:
    """Whether the report already recorded is newer than this transaction's.

    Scoped to the pull request the current report is about, since a record for
    some other pull request says nothing about this one's revisions. An EQUAL
    revision counts too, since `refuses_the_record` answers a replay under the
    recorded receipt before it asks this.
    """
    if current is None:
        return False
    if current.subject.pr_number != pending.subject.pr_number:
        return False
    return current.report_revision >= pending.report_revision


def refuses_the_record(
    state: PinnedState, pending: _records.PendingReport,
) -> str:
    """Why this record cannot be acted on beside the settled pair, as the one sentence a park quotes.

    "" is a pair that stands in nothing's way: this transaction's own
    completion, one it goes on to replace, or none at all.
    """
    damaged = damaged_companions(state)
    if damaged:
        return damaged
    handoff = _settlement.read_handoff(state)
    current = _settlement.read_current_report(state)
    if handoff is not None and handoff.receipt == pending.receipt:
        if settles_this_transaction(handoff, current, pending):
            return ""
        return DISAGREEING_HANDOFF
    return STALE_RECORD if supersedes_the_record(current, pending) else ""


def finished_this_transaction(
    state: PinnedState, pending: _records.PendingReport,
) -> bool:
    """Whether a handoff already recorded is THIS transaction's completion.

    True only under the same receipt and where `settles_this_transaction`
    holds, which is what keeps a record whose report was never published from
    being dropped as finished.
    """
    handoff = _settlement.read_handoff(state)
    if handoff is None or handoff.receipt != pending.receipt:
        return False
    return settles_this_transaction(
        handoff, _settlement.read_current_report(state), pending,
    )
