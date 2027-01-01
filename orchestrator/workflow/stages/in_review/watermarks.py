# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The carry of the issue-side watermark over this stage's posts, and an unset watermark's start.

Neither crosses a comment it reads and cannot vouch for: on the issue side each walks forward
and stops at the first. What vouches for one, and how the two reads behind a walk bound it, is
in `docs/state-machine.md#pinned-state` ("Pinned state", under its in-review watermarks).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_records as _delivery_records,
    run_grant_request as _run_grant_request,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.stages.in_review import (
    models as _models,
    surfaces as _surfaces,
)
from orchestrator.workflow.stages.validating import (
    watermarks as _validating_watermarks,
)

log = logging.getLogger("orchestrator.workflow")

_UNREAD_FROM_THE_BEGINNING = 0

_REVIEW_SURFACE_KEYS = (
    "pr_last_review_comment_id",
    "pr_last_review_summary_id",
)


def _comment_created_at(comment) -> datetime | None:
    """Return a tz-aware datetime for a comment, or None if unavailable.

    PullRequestReview surfaces its timestamp as `submitted_at` rather than
    `created_at`, so either is read. Naive datetimes are interpreted as UTC.
    """
    ca = getattr(comment, "created_at", None)
    if ca is None:
        ca = getattr(comment, "submitted_at", None)
    if ca is None:
        return None
    if ca.tzinfo is None:
        return ca.replace(tzinfo=UTC)
    return ca


def _nobody_is_owed(
    comment, on_the_thread: bool, answered: _models._AnsweredIssueSpace,
) -> bool:
    """Whether one comment above the watermark is something no reader is
    still owed: a post the ledger or the hidden marker says is ours, a comment
    a prompt's record or the thread's delivered stretch covers, or a bare
    run-grant command.

    One numbered above what the walk's reads prove complete
    (`answered.known_through`) is owed whatever it is.
    """
    if answered.known_through is None or comment.id > answered.known_through:
        return False
    if _validating_watermarks._is_orchestrator_comment(comment, answered.ours):
        return True
    if comment.id in answered.delivered:
        return True
    if on_the_thread and answered.consumed.covers(comment.id):
        return True
    return _run_grant_request._is_bare_command(comment)


def _delivered_here(
    delivered: _delivery_records.PromptDeliverySnapshot | None,
) -> set:
    """The ids one frozen prompt record leaves no reader owed.

    Its DELIVERED half is what a developer read. Its FILTERED half is what the
    reading behind that prompt refused, which the walk may cross. What the
    excerpt bound OMITTED is in neither half, so this record vouches for
    none of it.
    """
    if delivered is None:
        return set()
    return {
        entry.id for entry in delivered.entries
        if entry.is_delivered or entry.is_filtered
    }


def _bump_in_review_watermarks(
    ctx: _models._InReviewContext,
    *,
    delivered: _delivery_records.PromptDeliverySnapshot | None = None,
) -> bool:
    """Carry the issue-side watermark (`pr_last_comment_id`) over what this
    tick wrote and whatever else `_nobody_is_owed` vouches for, stopping at the
    first comment it does not. The other two watermarks do not move.

    `delivered` is the record of what a prompt delivered, and None where no run
    read one through.

    A surface this call cannot re-read leaves the watermark exactly where it was
    and answers False rather than raising: a park asks this AFTER its notice is
    posted and BEFORE the write that records the park, and a raise would strand a
    notice with nothing durable behind it for the next poll to say again. True
    where both surfaces read.
    """
    watermark = ctx.state.get(_pinned_keys.PR_LAST_COMMENT_ID)
    if not isinstance(watermark, int):
        watermark = None
    try:
        above = _surfaces._issue_space_above(
            ctx.gh, ctx.issue, ctx.pr, watermark,
        )
    except Exception:
        log.exception(
            "issue=#%s could not be re-read to carry `pr_last_comment_id` "
            "over this tick's own post; leaving it where it was",
            ctx.issue.number,
        )
        return False
    answered = _models._AnsweredIssueSpace(
        ours=set(_comments._orchestrator_ids(ctx.state)),
        consumed=_thread_delivery.DeliveredThread.read(ctx.state),
        delivered=_delivered_here(delivered),
    ).read_through(above, watermark)
    for comment, on_the_thread in above:
        if not _nobody_is_owed(comment, on_the_thread, answered):
            break
        watermark = comment.id
    if watermark is not None:
        ctx.state.set(_pinned_keys.PR_LAST_COMMENT_ID, watermark)
    return True


def _initialize_unset_watermarks(
    gh: GitHubClient, issue: Issue, pr, state: PinnedState,
) -> None:
    """Initialize every in_review watermark this issue carries unset, and
    ask for the pinned write that records them.

    The issue side starts where validating's own approval-handoff walk ends,
    the two review surfaces at 0. A watermark already set is left exactly as it
    is, whatever its value. A thread that will not answer raises out of here
    before anything is staged or written.
    """
    initialized = _initialize_issue_side(gh, issue, pr, state)
    for review_surface in _REVIEW_SURFACE_KEYS:
        if state.get(review_surface) is None:
            state.set(review_surface, _UNREAD_FROM_THE_BEGINNING)
            initialized = True
    if initialized:
        gh.write_pinned_state(issue, state)


def _initialize_issue_side(
    gh: GitHubClient, issue: Issue, pr, state: PinnedState,
) -> bool:
    """Initialize `pr_last_comment_id` where it is unset, and say whether it was."""
    if state.get(_pinned_keys.PR_LAST_COMMENT_ID) is not None:
        return False
    walked, _ = _validating_watermarks._latest_pr_comment_ids(
        gh, issue, pr, state,
    )
    state.set(
        _pinned_keys.PR_LAST_COMMENT_ID,
        _validating_watermarks._ratchet_watermark(None, walked),
    )
    return True
