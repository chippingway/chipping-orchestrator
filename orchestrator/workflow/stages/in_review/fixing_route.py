# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What in_review hands the fixing stage: the batch's bookmarks, a refreshed hash, and the label.

Why the batch is bookmarked while no watermark moves is in
`docs/state-machine.md#pinned-state` ("Pinned state", under its fix routing).
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    content_hash as _content_hash,
    usage as _usage,
)
from orchestrator.workflow.stages.in_review import models as _models
from orchestrator.workflow.state import WorkflowLabel


def _record_pending_fix_bookmarks(
    state: PinnedState,
    issue_space_new: list,
    review_space_new: list,
    review_summary_new: list,
) -> None:
    """Bookmark the fresh-feedback batch for the fixing handler: per id
    namespace, the max id plus the full id list. A namespace with nothing in the
    batch keeps the keys it has.
    """
    for max_key, ids_key, batch in (
        ("pending_fix_issue_max_id", "pending_fix_issue_ids", issue_space_new),
        ("pending_fix_review_max_id", "pending_fix_review_ids", review_space_new),
        (
            "pending_fix_review_summary_max_id",
            "pending_fix_review_summary_ids",
            review_summary_new,
        ),
    ):
        if batch:
            state.set(max_key, max(feedback.id for feedback in batch))
            state.set(ids_key, [feedback.id for feedback in batch])


def _route_feedback_to_fixing(
    ctx: _models._InReviewContext,
    issue_space_new: list,
    review_space_new: list,
    review_summary_new: list,
) -> None:
    """Relabel the issue to `fixing`, then ask for the write of `pending_fix_at`, the batch's
    bookmarks, the refreshed hash, and a standing park taken down.

    Why `user_content_hash` is refreshed ahead of the batch's answer is in
    `docs/state-machine.md#_handle_in_review-label-in_review` ("`_handle_in_review`").
    """
    state = ctx.state
    state.set(_pinned_keys.PENDING_FIX_AT, _usage._now_iso())
    _record_pending_fix_bookmarks(
        state, issue_space_new, review_space_new, review_summary_new,
    )
    state.set(
        _pinned_keys.USER_CONTENT_HASH,
        _content_hash._compute_user_content_hash(ctx.issue, _comments._orchestrator_ids(state)),
    )
    # If we were parked awaiting human, the comment that triggered this route is
    # the human signal -- clear the park flags so the fixing handler is not
    # greeted with stale awaiting_human state.
    state.clear_park()
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.FIXING)
    ctx.gh.write_pinned_state(ctx.issue, state)
