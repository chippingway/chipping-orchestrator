# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The four surfaces a human can answer a finished PR on, read as one batch.

What each surface is scanned past, and what a fresh batch earns, is in
`docs/state-machine.md#_handle_in_review-label-in_review` ("`_handle_in_review`").
"""
from __future__ import annotations

from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    comments as _comments,
    run_grant_request as _run_grant_request,
)
from orchestrator.workflow.stages.implementing import worktree as _dev_worktree
from orchestrator.workflow.stages.in_review import (
    fixing_route as _fixing_route,
    models as _models,
    surfaces as _surfaces,
    watermarks as _watermarks,
)


def _drop_orchestrator_comments(comments, orchestrator_ids) -> list:
    """Drop this orchestrator's own posts and bare run-grant commands from an
    issue-thread / PR-conversation comment stream.

    A post is known by its recorded id or by the hidden body marker. The
    command is a control rather than feedback on either surface.
    """
    return [
        comment
        for comment in comments
        if comment.id not in orchestrator_ids
        and _comments._ORCH_COMMENT_MARKER not in (comment.body or "")
        and not _run_grant_request._is_bare_command(comment)
    ]


def _fresh_issue_space(ctx: _models._InReviewContext, orchestrator_ids) -> list:
    """Merge fresh issue-thread and PR-conversation feedback -- one shared
    IssueComment id namespace -- into a single stream, ascending by id: trusted
    authors' comments, less what `_drop_orchestrator_comments` drops.
    """
    unread = _drop_orchestrator_comments(
        _surfaces._unread_issue_thread(ctx.gh, ctx.issue, ctx.state)
        + _surfaces._unread_pr_conversation(ctx.gh, ctx.pr, ctx.state),
        orchestrator_ids,
    )
    return filter_trusted(sorted(unread, key=lambda comment: comment.id))


def _scan_fresh_pr_feedback(ctx: _models._InReviewContext):
    """Collect fresh feedback from trusted authors across the four in_review
    surfaces (issue thread, PR conversation, inline review, review summary).

    Returns `(issue_space_new, review_space_new, review_summary_new)`, each
    already sorted ascending by id, the first holding both the issue thread and
    the PR conversation.
    """
    orchestrator_ids = _comments._orchestrator_ids(ctx.state)
    issue_space_new = _fresh_issue_space(ctx, orchestrator_ids)
    review_space_new = filter_trusted(sorted(
        ctx.gh.pr_inline_comments_after(
            ctx.pr, ctx.state.get("pr_last_review_comment_id"),
        ),
        key=lambda comment: comment.id,
    ))
    review_summary_new = filter_trusted(sorted(
        ctx.gh.pr_reviews_after(
            ctx.pr, ctx.state.get("pr_last_review_summary_id"),
        ),
        key=lambda review: review.id,
    ))
    return issue_space_new, review_space_new, review_summary_new


def _stay_parked(state: PinnedState, new_comments: list) -> bool:
    """True when an awaiting-human park must stay silent this tick.

    Nothing new was said, or the park is the base refresh's, whose reply is not
    feedback to route (`docs/state-machine.md#base-refresh`).
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return (
        not new_comments
        or state.get(_pinned_keys.PARK_REASON)
        in _base_sync_state._AUTO_REBASE_PARK_REASONS
    )


def _consume_fresh_feedback(ctx: _models._InReviewContext) -> bool:
    """Scan the four in_review surfaces and either stay silently parked or route
    fresh human feedback to `fixing`.

    Returns True when the tick is fully handled here (stayed parked or routed to
    `fixing`); False when no park stands and nothing fresh was said.

    Feedback is handed to a stage that resumes a developer, so the branch and a
    standing checkout are admitted before anything is recorded here; one
    refused raises `naming.BranchRefused`, with or without fresh feedback.
    """
    _dev_worktree._admitted_resume(ctx.spec, ctx.issue, ctx.state)
    _watermarks._initialize_unset_watermarks(ctx.gh, ctx.issue, ctx.pr, ctx.state)
    issue_space_new, review_space_new, review_summary_new = (
        _scan_fresh_pr_feedback(ctx)
    )
    new_comments = issue_space_new + review_space_new + review_summary_new
    if _stay_parked(ctx.state, new_comments):
        return True
    if not new_comments:
        return False
    _fixing_route._route_feedback_to_fixing(
        ctx, issue_space_new, review_space_new, review_summary_new,
    )
    return True
