# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Why a settled developer report, or the subject naming it, may be handed to no reviewer, off the records alone.

Nothing here makes a request: a reading the location or the issue has to be asked for is the caller's. What a
refusal leaves the round is in `docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_records as _records,
    report_settlement_state as _settlement,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.stages.validating import state as _validating_state

UNREADABLE = (
    "the report this pull request is recorded as carrying is written on the "
    "pinned comment in a shape this orchestrator cannot read"
)

MOVED = (
    "the report this issue last settled is about PR #{settled}, not the pull "
    "request under review"
)

STALE = (
    "the report this issue records as current disagrees with the handoff that "
    "settled it, so neither says which revision is the latest"
)

MOVED_COMMIT = (
    "the report this issue last settled is about commit `{reported}`, and the "
    "pull request now stands on `{head}`"
)

MOVED_REQUIREMENTS = (
    "the report this issue last settled was written against requirements the "
    "issue has since moved past"
)


def settled_refusal(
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
        return UNREADABLE
    if current.subject.pr_number != number:
        return MOVED.format(settled=current.subject.pr_number)
    handoff = _settlement.read_handoff(state)
    if handoff is None or (
        handoff.pr_number, handoff.report_revision, handoff.source_sha,
    ) != (
        current.subject.pr_number, current.report_revision,
        current.subject.source_sha,
    ):
        return STALE
    return ""


def outran_the_drift_check(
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


def stale_refusal(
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
        return MOVED_COMMIT.format(reported=report.source_sha, head=subject.commit)
    if report.requirements_revision != state.get(_pinned_keys.USER_CONTENT_HASH):
        return MOVED_REQUIREMENTS
    return ""
