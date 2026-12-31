# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The batch that started the loop, rebuilt from the ids its route recorded, and the clear that retires them.

A surface is rebuilt from its recorded id list alone, never from the max id
beside it (`in_review/fixing_route`). Filtering by id drops the orchestrator's
own comments too, whose ids were never in the batch.

What each bookmark records, and which reader each rebuilt surface settles, are
in `docs/state-machine.md#pinned-state` ("Pinned state", under its fix routing).
"""
from __future__ import annotations

from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values

# The id lists the in_review route records, one per id space: the two
# IssueComment surfaces' shared one, the inline review comments', and the
# review summaries'.
_ISSUE_IDS = "pending_fix_issue_ids"
_REVIEW_IDS = "pending_fix_review_ids"
_SUMMARY_IDS = "pending_fix_review_summary_ids"
BATCH_IDS = (_ISSUE_IDS, _REVIEW_IDS, _SUMMARY_IDS)

# Every bookmark either fix route leaves, and the value clearing it writes, as
# pairs the size gate can apply inside its own durable write. The last is the
# validating route's replay anchor, cleared with the in_review route's so a
# session-failure park never replays an already-addressed reviewer round.
_CLEARED_BOOKMARKS = (
    (_pinned_keys.PENDING_FIX_AT, None),
    ("pending_fix_issue_max_id", None),
    ("pending_fix_review_max_id", None),
    ("pending_fix_review_summary_max_id", None),
    (_ISSUE_IDS, None),
    (_REVIEW_IDS, None),
    (_SUMMARY_IDS, None),
    (_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, None),
)


def _cleared_pending_fix_bookmarks() -> tuple:
    """The pinned fields a cleared fix route leaves, as key/value pairs."""
    return _CLEARED_BOOKMARKS


def _clear_pending_fix_bookmarks(state) -> None:
    for key, cleared in _CLEARED_BOOKMARKS:
        state.set(key, cleared)


def _pending_fix_id_set(state, ids_key: str) -> set:
    """The batch ids one surface's recorded `pending_fix_*_ids` list names.

    A list that is missing, or damaged -- not a list, or carrying a member that
    is not a whole comment id -- names no batch at all.
    """
    recorded = state.get(ids_key)
    if not isinstance(recorded, list) or not all(
        _pinned_values.whole_number(member) for member in recorded
    ):
        return set()
    return set(recorded)


def _reviewer_anchor_comment(gh, pr, state):
    """Fetch the validating-route reviewer-feedback replay anchor, or None.

    Re-fetched by id from the PR conversation, where it was posted, with no
    author filter applied. None when the anchor is unset or not a whole comment
    id, or the read came back without that comment.
    """
    anchor_id = state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID)
    if not _pinned_values.whole_number(anchor_id):
        return None
    for pr_comment in gh.pr_conversation_comments_after(pr, None):
        if pr_comment.id == anchor_id:
            return pr_comment
    return None


def _reconstruct_issue_space(gh, issue, pr, state, comments) -> tuple:
    """The batch's two IssueComment surfaces, rebuilt APART.

    One recorded id set, because GitHub numbers the issue thread and the pull
    request's conversation from one space. The issue thread is cut from
    `comments`, the caller's own read of it, so the replay is quoted off the
    read its requirements fingerprint is taken from; None takes one here.
    """
    recorded = _pending_fix_id_set(state, _ISSUE_IDS)
    if not recorded:
        return [], []
    return (
        _matched(gh.comments_after(issue, None, comments=comments), recorded),
        _matched(gh.pr_conversation_comments_after(pr, None), recorded),
    )


def _reconstruct_review_surfaces(gh, pr, state) -> tuple:
    """The batch's inline review comments and review summaries, each apart.

    Two id spaces, each fetched only where its bookmark names something.
    """
    inline_ids = _pending_fix_id_set(state, _REVIEW_IDS)
    summary_ids = _pending_fix_id_set(state, _SUMMARY_IDS)
    return (
        _matched(gh.pr_inline_comments_after(pr, None), inline_ids)
        if inline_ids else [],
        _matched(gh.pr_reviews_after(pr, None), summary_ids)
        if summary_ids else [],
    )


def _matched(read, recorded: set) -> list:
    """One surface's recorded batch items, sorted by id.

    An id recorded at route time that this surface does not carry simply is
    not here -- posted on the other half of a shared space, say, or deleted on
    GitHub since.
    """
    return sorted(
        (found for found in read if found.id in recorded),
        key=lambda found: found.id,
    )
