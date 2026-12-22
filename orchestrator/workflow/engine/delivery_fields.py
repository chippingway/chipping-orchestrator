# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The names a developer prompt's delivery is spelled in.

The four surfaces an input may enter a prompt from, the status each evaluated
input is recorded under, the reason a filtered one was refused for, and the
pinned watermark fields a settlement writes: `last_action_comment_id`,
`pr_last_comment_id`, `pr_last_review_comment_id`, `pr_last_review_summary_id`,
`delivered_through_comment_id`, and the requirements revision
`user_content_hash`. The pinned names are a current format (C-03); the owners
that import this module take their spelling from here.

This module imports nothing from `orchestrator.github` or from the rest of the
engine, so an owner that only names a field or a surface depends on nothing
that classifies, records, or settles a delivery.
"""
from __future__ import annotations

# The four distinct surfaces whose inputs may enter an agent prompt.
SURFACE_ISSUE_THREAD = "issue_thread"
SURFACE_PR_CONVERSATION = "pr_conversation"
SURFACE_INLINE_REVIEW = "inline_review"
SURFACE_REVIEW_SUMMARY = "review_summary"

SURFACES = frozenset((
    SURFACE_ISSUE_THREAD,
    SURFACE_PR_CONVERSATION,
    SURFACE_INLINE_REVIEW,
    SURFACE_REVIEW_SUMMARY,
))

# Status of each input evaluated for delivery.
STATUS_DELIVERED = "delivered"
STATUS_PARTIALLY_OMITTED = "partially_omitted"
STATUS_OMITTED = "omitted"
STATUS_FILTERED = "filtered"

STATUSES = frozenset((
    STATUS_DELIVERED,
    STATUS_PARTIALLY_OMITTED,
    STATUS_OMITTED,
    STATUS_FILTERED,
))

# Specific filtering reasons retained in the snapshot.
REASON_UNTRUSTED_AUTHOR = "untrusted_author"
REASON_FORGED_MARKER = "forged_marker"
REASON_STATE_COMMENT = "state_comment"
REASON_ORCHESTRATOR_COMMENT = "orchestrator_comment"

# Pinned field names preserved verbatim.
PINNED_LAST_ACTION_COMMENT_ID = "last_action_comment_id"
PINNED_PR_LAST_COMMENT_ID = "pr_last_comment_id"
PINNED_PR_LAST_REVIEW_COMMENT_ID = "pr_last_review_comment_id"
PINNED_PR_LAST_REVIEW_SUMMARY_ID = "pr_last_review_summary_id"
PINNED_USER_CONTENT_HASH = "user_content_hash"
# How far the issue thread has been handed to a developer, apart from the reply
# boundary a park waits above.
PINNED_DELIVERED_THROUGH = "delivered_through_comment_id"

WATERMARK_FIELDS = (
    PINNED_LAST_ACTION_COMMENT_ID,
    PINNED_PR_LAST_COMMENT_ID,
    PINNED_PR_LAST_REVIEW_COMMENT_ID,
    PINNED_PR_LAST_REVIEW_SUMMARY_ID,
    PINNED_DELIVERED_THROUGH,
)
