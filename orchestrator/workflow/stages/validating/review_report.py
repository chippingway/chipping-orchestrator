# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer report a reviewer is handed, resolved and re-read first.

A reviewer judges the work by the diff AND by the report of it, and it is
handed that report rather than left to find one: a reviewer fetching the pull
request picks whichever report it happens to read, and the recent-comment
excerpt its prompt quotes is bounded and covers the issue thread alone.

What is resolved here is the report last settled, and no other is looked for: a
refusal is one no retry settles, so the round parks on it, while a reading nobody
could take holds the tick for the next one instead. What a report is refused for,
and what a hold writes, are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.github import pull_request_reports as _pr_reports
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    delivery_records as _delivery_records,
    report_records as _records,
    report_settled_reading as _settled_reading,
    report_settlement_state as _settlement,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.validating import (
    report_settlement as _report_settlement,
    review_comment as _review_comment,
    state as _validating_state,
)

log = logging.getLogger("orchestrator.workflow")

_UNREPORTED = (
    "no developer report is recorded for it, so a reviewer would be judging "
    "work nobody has described"
)

_UNREADABLE = (
    "the report this pull request is recorded as carrying is written on the "
    "pinned comment in a shape this orchestrator cannot read"
)

_MOVED = (
    "the report this issue last settled is about PR #{settled}, not the pull "
    "request under review"
)

_STALE = (
    "the report this issue records as current disagrees with the handoff that "
    "settled it, so neither says which revision is the latest"
)

_MISSING = (
    "the report this issue last settled is no longer at the location it was "
    "recorded at"
)

_EDITED = (
    "the report this issue last settled was edited, cut short, or rewritten "
    "under an author this deployment does not trust since it was recorded, so "
    "it is no longer the revision a reviewer may be handed"
)

_MOVED_COMMIT = (
    "the report this issue last settled is about commit `{reported}`, and the "
    "pull request now stands on `{head}`"
)

_MOVED_REQUIREMENTS = (
    "the report this issue last settled was written against requirements the "
    "issue has since moved past"
)

# What each reading short of PRESENT refuses the review for. UNCONFIRMED is
# absent on purpose: a reading nobody could take holds instead.
_REFUSED = MappingProxyType({
    _pr_reports.ReportPresence.ABSENT: _MISSING,
    _pr_reports.ReportPresence.CHANGED: _EDITED,
})


def _resolves_the_subject(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pr_number,
    delivered: _delivery_records.PromptDeliverySnapshot,
) -> _review_comment._ResolvedSubject | None:
    """The subject this round's reviewer is handed, or None where it is not.

    None is a tick this owner ended: a comment read afresh that does not carry
    the records `state` does (`review_comment._resolved_over`), over which
    nothing is decided or written, a refusal it parked, or a hold for the
    next tick -- a reading it could not take, or a thread that moved past what
    the reviewer was due -- with a `reviewer_cyber_policy` park a continue
    cleared into this round put back as the comment holds it
    (`state._keeps_the_flagged_park`). A subject read whole is held
    to the staleness rules here, since they are about handing
    a report to a reviewer; a subject read again once the reviewer returns is
    held to equality with this one instead.
    """
    subject, refusal = _reads_the_subject(
        gh, issue, state, pr_number, delivered.requirements_revision or "",
    )
    resolved_over = _review_comment._resolved_over(gh, issue, state)
    if resolved_over is None:
        return None
    if subject is not None and _outran_the_drift_check(state, subject):
        log.info(
            "issue=#%d thread moved past what its reviewer was due to be "
            "handed; holding for the drift road", issue.number,
        )
        _validating_state._discharges_the_owed_round(state)
        subject = None
    elif subject is not None:
        refusal = _stale_refusal(state, subject)
    if refusal:
        _report_settlement._parks(gh, issue, state, refusal)
        return None
    if subject is None:
        # Either hold -- a reading nobody could take, or a thread that moved
        # past what the reviewer was due -- spends no cyber-policy continue
        # that bought the round.
        _validating_state._keeps_the_flagged_park(state, resolved_over)
        log.info(
            "issue=#%d holding the review for the next tick", issue.number,
        )
        gh.write_pinned_state(issue, state)
        return None
    return _review_comment._ResolvedSubject(subject, resolved_over)


def _reads_the_subject(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    pr_number,
    requirements: str,
) -> tuple[_review_subjects.ReviewSubject | None, str]:
    """The subject as it stands, or why none may be handed, posting nothing.

    `(subject, "")` where one is handed, `(None, refusal)` where no report is recorded as
    settled or the settled one is refused, and `(None, "")` where a reading could not be taken.
    The pull request's head is read first, since a subject names the
    commit the pull request carries and a head nobody could read is none.
    """
    number = _pinned_values.as_identity(pr_number)
    commit = _pull_request_head(gh, issue, number)
    if commit is None:
        return None, ""
    if not _settlement.carries_settled_record(state):
        return None, _UNREPORTED
    report, refusal = _settled_report(gh, state, number)
    if report is None:
        return None, refusal
    return _review_subjects.ReviewSubject(
        pr_number=number,
        commit=commit,
        requirements_revision=requirements,
        report=report,
    ), ""


def _pull_request_head(
    gh: GitHubClient, issue: Issue, number: int | None,
) -> str | None:
    """The commit the pull request stands on, "" with none, None unread."""
    if number is None:
        return ""
    try:
        head = gh.get_pr(number).head.sha
    except Exception:
        log.exception(
            "issue=#%d could not read PR #%d to name the commit its reviewer "
            "is handed", issue.number, number,
        )
        return None
    return head or ""


def _settled_report(
    gh: GitHubClient, state: PinnedState, number: int | None,
) -> tuple[_review_subjects.ReviewReport | None, str]:
    """The complete settled report re-read, or why none is handed.

    The pinned pair is judged before anything is requested, then the location
    is read. A refusal answers `(None, refusal)` and an unreadable location
    `(None, "")`.
    """
    current = _settlement.read_current_report(state)
    refusal = _settled_refusal(state, current, number)
    if refusal:
        return None, refusal
    presence, text = _settled_reading.carried_text(gh, state, current)
    if presence is not _pr_reports.ReportPresence.PRESENT:
        return None, _REFUSED.get(presence, "")
    return _review_subjects.ReviewReport(
        text=text,
        report_revision=current.report_revision,
        content_revision=current.content_revision,
        source_sha=current.subject.source_sha,
        requirements_revision=current.subject.requirements_revision,
        location=current.location,
    ), ""


def _outran_the_drift_check(
    state: PinnedState, subject: _review_subjects.ReviewSubject,
) -> bool:
    """Whether a reviewer would be handed requirements newer than it was due.

    Due the drift baseline, or the thread through the reply that bought the
    round where one did and said how far it reached. Only where there is a
    report the newer words could be missing from.
    """
    if subject.report is None:
        return False
    due = state.get(_pinned_keys.USER_CONTENT_HASH)
    through = state.get(_validating_state._ROUND_BOUGHT_THROUGH)
    owed = state.get(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND)
    if owed == _validating_state._ROUND_BOUGHT_BY_A_REPLY and through:
        due = through
    return subject.requirements_revision != due


def _stale_refusal(
    state: PinnedState, subject: _review_subjects.ReviewSubject,
) -> str:
    """Why a report read intact is too old to hand this reviewer, or "".

    Against the head the pull request stands on, and against the requirements
    baseline the drift check holds the issue to.
    """
    report = subject.report
    if report is None:
        return ""
    if report.source_sha != subject.commit:
        return _MOVED_COMMIT.format(reported=report.source_sha, head=subject.commit)
    if report.requirements_revision != state.get(_pinned_keys.USER_CONTENT_HASH):
        return _MOVED_REQUIREMENTS
    return ""


def _settled_refusal(
    state: PinnedState,
    current: _records.CurrentReport | None,
    number: int | None,
) -> str:
    """Why the settled pair can hand no reviewer a report, or "".

    The pair is written in one write, so a current report its handoff does not
    describe -- another revision, another pull request, another commit -- is
    one of them replaced by something other than a settlement.
    """
    if current is None:
        return _UNREADABLE
    if current.subject.pr_number != number:
        return _MOVED.format(settled=current.subject.pr_number)
    handoff = _settlement.read_handoff(state)
    if handoff is None or (
        handoff.pr_number, handoff.report_revision, handoff.source_sha,
    ) != (
        current.subject.pr_number, current.report_revision,
        current.subject.source_sha,
    ):
        return _STALE
    return ""
