# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The refresh-time route a PR-having worktree takes back to merge-ready.

This is the workflow's base-rewrite coordinator. It holds no git and no GitHub
write of its own; what it owns is the order the git `base_sync` gates, the
`auto_rebase` startup, and the publication beside it are called in, and
that order is the contract. Every gate in ``eligibility`` is asked before
``startup`` is allowed to move HEAD, because each of them is a reason to leave
the worktree as it stands. Crash recovery is settled before a new rebase is
begun, so an anchor an earlier tick pinned is not rewritten out from under the
comparison that would have resolved it. Only then does ``startup`` anchor and
run the rebase, and only a rebase that returns a known pre-rebase SHA reaches
the publication; ``startup`` has held, routed, or parked every other.

What each road does, and the labels, parks, and pull requests it is refused
for, are in `docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

from github.PullRequest import PullRequest

from orchestrator.git.base_sync import eligibility, refresh_selection
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRequest,
)
from orchestrator.git.base_sync.state import _PENDING_PUSH_SHA
from orchestrator.workflow.auto_rebase import startup
from orchestrator.workflow.engine import (
    rewrite_landing_moved as _landing_moved,
    rewrite_publication as _rewrite_publication,
    rewrite_recovery as _rewrite_recovery,
    rewrite_replies as _rewrite_replies,
)


def _publish_auto_rebase_from_pr(
    context: _AutoRebaseContext, pr: PullRequest, consumed_comment_id: int | None,
) -> None:
    """Complete the recovery / rebase / publish phase for an open PR."""
    recovery = _rewrite_recovery.decides(context, consumed_comment_id)
    if not recovery.should_continue:
        return
    if _held_past_the_anchor(context):
        return
    if not eligibility._normal_auto_rebase_can_start(context):
        return

    # The retry the reply asked for is staged read before the anchor's write
    # spends the reply, so the two land together.
    released = _rewrite_replies.released_by(context.state, recovery.consumed_comment_id)
    _rewrite_replies.records_the_retry(context.gh, context.issue, context.state, released)
    before_sha = startup._start_auto_rebase(
        context, pr, recovery.consumed_comment_id,
    )
    if before_sha is None:
        return

    _rewrite_publication.publishes(context, before_sha)


def _held_past_the_anchor(context: _AutoRebaseContext) -> bool:
    """Whether a record the anchor set aside holds the branch, now that the recovery let the tick go on.

    Beside a standing anchor the refresh asked only part of its selection
    (`refresh_selection._state_holds_the_branch`). A recovery that lets the
    tick go on has taken the anchor down, so a rebase begun now is a new
    rewrite with no anchor beside it, and the refresh's selection is asked
    again of the comment as the recovery left it. False where the route began
    with no anchor, since the selection was then asked whole.
    """
    if not context.pending_pre_rebase_sha:
        return False
    return refresh_selection._issue_skips_base_sync(
        context.issue, context.issue.number, context.state, context.worktree,
    )


def _answers_an_anchor_under_a_park(context: _AutoRebaseContext) -> None:
    """Answer an anchor a park stands over, and start nothing else.

    The pull request is asked first, whichever park stands: over one that
    merged or closed what is owed is the end of the attempt's whole handoff
    (`git/base_sync/terminal_handoff.py`), not a recovery. Past a pull request
    that reads open, only a stage's park is owed the recovery
    (`eligibility._answers_only_the_anchor`), with no reply spent. Whatever the
    recovery hands back, no rebase of this tick's follows it. A park this
    refresh left goes on waiting for its reply.
    """
    if not context.pending_pre_rebase_sha:
        return
    if eligibility._open_auto_rebase_pr(context) is None:
        return
    if eligibility._answers_only_the_anchor(context):
        _rewrite_recovery.decides(context, None)


def _sync_unreadable_pr_worktree(request: _AutoRebaseRequest) -> None:
    """Answer an anchor over a checkout whose lag against base cannot be read.

    Asked on the same gates, in the same order, as `_sync_pr_worktree_to_base`. Only the step
    past them differs. There is no lag to route on and no head worth comparing, so nothing is
    fetched and nothing is classified: the recovery answers it directly
    (`rewrite_recovery.answers_an_unreadable_checkout`).
    """
    context = request.to_context(_PENDING_PUSH_SHA)
    if not eligibility._auto_rebase_label_is_eligible(context, _landing_moved.abandons_unproved):
        return
    retry = eligibility._auto_rebase_retry_decision(context)
    if eligibility._open_auto_rebase_pr(context) is None:
        return
    if retry.should_continue or eligibility._answers_only_the_anchor(context):
        _rewrite_recovery.answers_an_unreadable_checkout(context, retry.consumed_comment_id)


def _sync_pr_worktree_to_base(request: _AutoRebaseRequest) -> None:
    """Answer the anchor a PR-having worktree carries, and rebase one that is behind base.

    The rebase and its push are one route since a local-only rebase without a
    push would diverge local HEAD from `pr.head.sha` and break every downstream
    gate that compares the two.

    A park a stage left is not rebased past: an attempted auto-rebase here
    would either re-open work that the human is meant to resolve or undermine
    the `MAX_REVIEW_ROUNDS` / `MAX_CONFLICT_ROUNDS` caps that exist precisely
    to require human intervention after repeated failures.

    The in_review watermarks are deliberately NOT advanced here.
    The refresh-time flow runs BEFORE any handler scans comments, so
    the newest comment may be an unread human "do not merge" / fix-request;
    advancing a watermark here would silently mark it consumed and later
    validation / merge would skip it. The next `_handle_in_review` scan drops
    the orchestrator's own PR notice
    (`stages/in_review/feedback._drop_orchestrator_comments`), so leaving the
    watermarks alone does not cause the orchestrator to "see" its own message
    as fresh feedback. The
    `pending_fix_*` bookmarks recorded by an `in_review` -> `fixing`
    route are left untouched too, so the next handler that resumes that route
    still finds them.
    """
    context = request.to_context(_PENDING_PUSH_SHA)
    if not eligibility._auto_rebase_label_is_eligible(context, _landing_moved.abandons_unproved):
        return

    retry = eligibility._auto_rebase_retry_decision(context)
    if not retry.should_continue:
        _answers_an_anchor_under_a_park(context)
        return
    pr = eligibility._open_auto_rebase_pr(context)
    if pr is None:
        return

    _publish_auto_rebase_from_pr(context, pr, retry.consumed_comment_id)
