# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two surfaces one IssueComment id space is read as, and their cursors.

The numbering is shared and the delivery record is not. Which cursors answer for
which surface, and why neither is copied into the other, is in
`docs/state-machine.md#pinned-state` ("Pinned state", under its in-review
watermarks).
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import thread_delivery as _thread_delivery


def _unread_issue_thread(
    gh: GitHubClient, issue: Issue, state: PinnedState, comments=None,
) -> list:
    """Issue-thread comments past `pr_last_comment_id` and outside the thread's delivered stretch.

    A comment quoting the pinned-state marker is left out, a human's among them.
    `comments` is a read the caller already holds, cut in place of the
    thread's own.
    """
    delivered = _thread_delivery.DeliveredThread.read(state)
    return [
        comment
        for comment in gh.comments_after(
            issue, state.get(_pinned_keys.PR_LAST_COMMENT_ID), comments=comments,
        )
        if not delivered.covers(comment.id)
    ]


def _unread_pr_conversation(gh: GitHubClient, pr, state: PinnedState) -> list:
    """PR-conversation comments past `pr_last_comment_id`, and past nothing
    else: the delivered stretch is the issue thread's alone.
    """
    return list(
        gh.pr_conversation_comments_after(
            pr, state.get(_pinned_keys.PR_LAST_COMMENT_ID),
        ),
    )


def _issue_space_above(
    gh: GitHubClient, issue: Issue, pr, floor: int | None,
) -> list[tuple]:
    """Both surfaces above `floor`, oldest first, each tagged with whether it
    is the issue thread.

    Unfiltered but for those quoting the pinned-state marker: the watermark
    walk decides what a comment above the mark may be, and the tag lets it
    apply the issue thread's delivered stretch to the issue thread alone. The
    issue thread is read FIRST, and the walk bounds itself by that order
    (`models._AnsweredIssueSpace.read_through`).
    """
    return sorted(
        [(comment, True) for comment in gh.comments_after(issue, floor)]
        + [
            (comment, False)
            for comment in gh.pr_conversation_comments_after(pr, floor)
        ],
        key=lambda pair: pair[0].id,
    )
