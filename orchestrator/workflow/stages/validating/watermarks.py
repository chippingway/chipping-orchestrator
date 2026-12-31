# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The walk the in-review watermark over the shared comment id space starts from.

This owner answers one question: how far that watermark may go without crossing
feedback no run received. Too high can advertise the PR as ready over a human
comment nobody read. The walk therefore advances only through comments it can
prove nobody is owed, and stops at the first it cannot vouch for. Which those
are, and why nothing above what the two reads prove complete is crossed, is in
`docs/state-machine.md#pinned-state` ("Pinned state", under its in-review
watermarks).

Self-authorship is decided by recorded id OR by the hidden body marker, and
never by login (`workflow/engine/comments` says why).

Stopping may strand the value low, under a reply already answered; in_review
drops that reply by the delivered stretch it reads the issue thread against as
well (`in_review/surfaces.py`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    run_grant_request as _run_grant_request,
    thread_delivery as _thread_delivery,
)


def _watermark_comment_pairs(
    issue_comments: list, pr_comments: list,
) -> list[tuple[Any, bool]]:
    return sorted(
        [(comment, True) for comment in issue_comments]
        + [(comment, False) for comment in pr_comments],
        key=lambda pair: pair[0].id,
    )


def _is_orchestrator_comment(comment, orchestrator_ids: set[int]) -> bool:
    return (
        comment.id in orchestrator_ids
        or _comments._ORCH_COMMENT_MARKER in (getattr(comment, "body", None) or "")
    )


@dataclass
class _WatermarkWalker:
    orchestrator_ids: set[int]
    delivered: _thread_delivery.DeliveredThread
    known_through: int | None
    watermark: int | None = None

    def consume(self, comment, is_issue_thread: bool) -> bool:
        if self.known_through is None or comment.id > self.known_through:
            return False
        # The delivered stretch is the issue thread's alone, so it vouches for no
        # comment on the pull request.
        already_delivered = is_issue_thread and self.delivered.covers(comment.id)
        if not (
            already_delivered
            or _is_orchestrator_comment(comment, self.orchestrator_ids)
            or _run_grant_request._is_bare_command(comment)
        ):
            return False
        self.watermark = comment.id
        return True


def _seed_watermark_past_self(
    issue_thread_comments: list,
    pr_conversation_comments: list,
    orchestrator_ids: set[int],
    delivered: _thread_delivery.DeliveredThread | None = None,
    known_through: int | None = None,
) -> int | None:
    """How far an in_review watermark may go over this snapshot, or None.

    Walk comments oldest-to-newest across both surfaces (issue thread and
    PR conversation share the IssueComment id space, so a single watermark
    covers both), advancing through the orchestrator's own posts, through any
    ISSUE-THREAD comment `delivered` covers, and through a bare
    `/orchestrator add-agent-runs` on either surface, and stopping at the
    first comment that is none of them, or that is numbered above `known_through`.
    A `delivered` of None covers nothing, and a `known_through` of None crosses
    nothing.

    Returns None when the walk crosses nothing.
    """
    walker = _WatermarkWalker(
        orchestrator_ids, delivered or _thread_delivery.DeliveredThread(None, None), known_through,
    )
    for comment, is_issue_thread in _watermark_comment_pairs(
        issue_thread_comments, pr_conversation_comments,
    ):
        if not walker.consume(comment, is_issue_thread):
            break
    return walker.watermark


def _latest_pr_comment_ids(
    gh: GitHubClient, issue: Issue, pr, state: PinnedState
) -> tuple[int | None, int | None]:
    """Return (issue-comment watermark, review-comment watermark) walked only
    past comments nobody is owed.

    The second value is always None: the orchestrator never posts inline PR
    review comments, so there is no leading self-run to advance past on
    that surface, and `orchestrator_comment_ids` records IDs in the
    IssueComment namespace only -- feeding it to `_seed_watermark_past_self`
    against the PullRequestComment namespace would falsely treat a human
    inline comment whose numeric id collides with a recorded bot id as
    self-authored, advancing the watermark past the human's feedback.
    """
    orchestrator_ids = _comments._orchestrator_ids(state)
    delivered = _thread_delivery.DeliveredThread.read(state)
    # The issue thread is read FIRST, which is what `known_through` bounds the
    # snapshot by.
    issue_thread = list(gh.comments_after(issue, None))
    pr_conversation = list(gh.pr_conversation_comments_after(pr, None))
    return (
        _seed_watermark_past_self(
            issue_thread, pr_conversation, orchestrator_ids,
            delivered=delivered,
            known_through=_thread_delivery.known_through(issue_thread, *delivered.recorded(), *orchestrator_ids),
        ),
        None,
    )


def _ratchet_watermark(prev, seeded):
    """Combine a previously-persisted in_review watermark with a freshly-seeded
    one, never moving backward.

    The persisted watermark may stand past feedback already delivered, and the
    walk behind the fresh one short of it, so without the max() that feedback
    could replay as "new". How far each goes is `engine/delivery_settlement.py`'s
    and `_seed_watermark_past_self`'s to say. Returns the max of the two
    when both are present, the one that exists otherwise, or 0 when neither
    does -- 0 scans the surface from its beginning, the lower bound that
    crosses nothing, and marks it as initialized so no later tick takes it
    for one that still needs a walk.
    """
    if isinstance(prev, int):
        return prev if seeded is None else max(seeded, prev)
    return 0 if seeded is None else seeded
