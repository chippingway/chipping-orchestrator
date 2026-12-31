# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""`/orchestrator continue` on a parked fix, and the batch it must not lose.

Resuming on the command text alone is the failure this owner exists to prevent:
a replay drops the session that failed, grounds a fresh one on the preserved
batch, and carries anything the operator wrote beside the command verbatim.
Which parks replay, which refuse, and what each answer consumes is in
`docs/state-machine.md#_handle_fixing-label-workflowfixing`.
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
    review_subjects as _review_subjects,
)
from orchestrator.workflow.engine.prompt_inputs import Comment
from orchestrator.workflow.stages.fixing import (
    bookmarks as _bookmarks,
    feedback as _feedback,
    models as _models,
)
from orchestrator.workflow.stages.implementing import session as _dev_session
from orchestrator.workflow.stages.validating import feedback_posts as _feedback_posts

log = logging.getLogger("orchestrator.workflow")


def _reconstruct_pending_fix_batch(
    gh, issue, pr, state, comments=None,
) -> _models._FixingFeedback:
    """Rebuild, per surface, the feedback batch that drove the round from the pinned `pending_fix_*` metadata.

    The author allowlist is re-applied here, not only at route
    time: `ALLOWED_ISSUE_AUTHORS` may change between the route and the
    `/orchestrator continue` replay, and an id recorded under the old list is
    no licence to quote its author under the new one.
    The validating route's anchor joins outside that filter (`_anchored`).

    `comments` is the caller's own read of the issue thread, which the rebuilt
    thread half is cut from (`bookmarks._reconstruct_issue_space`). A park with
    no readable id list on any surface, and no anchor, rebuilds nothing.
    """
    thread, conversation = _bookmarks._reconstruct_issue_space(
        gh, issue, pr, state, comments,
    )
    inline, summaries = _bookmarks._reconstruct_review_surfaces(gh, pr, state)
    return _models._FixingFeedback(
        issue_thread=Comment.trusted(thread),
        pr_conversation=_anchored(
            gh, pr, state, Comment.trusted(conversation),
        ),
        review_comments=Comment.trusted(inline),
        review_summaries=Comment.trusted(summaries),
    )


def _anchored(gh, pr, state, rebuilt: list) -> list:
    """The PR conversation this replay rebuilt, plus the validating anchor.

    Consulted only where `pending_fix_at` is unset, so a stale anchor an
    earlier validating park left is not added to an in_review-route batch. It
    is the orchestrator's own reviewer output, which the author allowlist could
    drop, so it joins unfiltered, on the PR conversation it was posted to.
    """
    if state.get(_pinned_keys.PENDING_FIX_AT) is not None:
        return rebuilt
    anchor = _bookmarks._reviewer_anchor_comment(gh, pr, state)
    if anchor is None or any(
        feedback_item.id == anchor.id for feedback_item in rebuilt
    ):
        return rebuilt
    return [Comment.read(anchor)] + rebuilt


def _carried_fresh_feedback(
    feedback: _models._FixingFeedback,
) -> _models._FixingFeedback:
    """Return the fresh comments a resume may show the dev, minus those that are the bare command and nothing else.

    Why those are dropped is in the docs section the module links. A comment
    carrying anything BESIDE the command line survives verbatim, command line
    included.

    What is dropped here is still handed to the settlement (`resume`).
    """
    return _models._FixingFeedback(
        issue_thread=_carrying(feedback.issue_thread),
        pr_conversation=_carrying(feedback.pr_conversation),
        review_comments=_carrying(feedback.review_comments),
        review_summaries=_carrying(feedback.review_summaries),
        known_through=feedback.known_through,
    )


def _carrying(read: list) -> list:
    """One surface's fresh items, minus the bare commands among them."""
    return [
        comment for comment in read
        if not _messages._is_bare_orchestrator_continue(comment)
    ]


def _commands_only(
    feedback: _models._FixingFeedback,
) -> _models._FixingFeedback:
    """The refused commands alone, each on the IssueComment surface it was posted on.

    A refusal hands the settlement the commands it answered and nothing else, and one typed into the pull request's
    conversation is not something the issue thread has delivered. How far the shared cursor then moves is the bound's
    to say (`thread_delivery.known_through_both`).
    """
    return _models._FixingFeedback(
        issue_thread=_messages._parse_orchestrator_continue(
            feedback.issue_thread,
        ),
        pr_conversation=_messages._parse_orchestrator_continue(
            feedback.pr_conversation,
        ),
        review_comments=[],
        review_summaries=[],
        known_through=feedback.known_through,
    )


def _replayed_findings(state, replayed: _models._FixingFeedback):
    """What the validating route's replay delivers of a change request: the findings of its anchored post, or None.

    The post is the one the anchor selects in the replayed conversation
    (`_anchored`); guidance quoted beside it delivers nothing. Its head and
    report are those of the subject the last returned reviewer recorded, the
    post's own wherever that reviewer's request is the one anchored.
    """
    anchor = state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID)
    if state.get(_pinned_keys.PENDING_FIX_AT) is not None or not _pinned_values.whole_number(anchor):
        return None
    posts = (comment.body for comment in replayed.pr_conversation if comment.id == anchor)
    post = next(posts, None)
    reviewed = state.get(_review_subjects.RETURNED_SUBJECT)
    return None if post is None else _feedback_posts.delivered_by(post, reviewed)


def _handle_continue_command(
    ctx: _models._FixingContext,
    feedback: _models._FixingFeedback,
) -> tuple:
    """Dispatch a `/orchestrator continue` operator command on a parked `fixing` issue, writing no pinned state.

    Returns `(action, items)`:

      * ``("replay", batch)`` -- a session-failure park WITH a reconstructable
        batch. Drops the failed dev session, so the retry re-grounds a FRESH one
        on the committed branch, and clears the park; `batch` joins the
        preserved batch with the fresh feedback minus the bare command.
      * ``("refuse", None)`` -- a content-free continue (every fresh comment is
        a bare command) on a park it cannot retry: one that needs real human
        guidance, or one with no reconstructable batch. Hands the settlement the
        command (`_commands_only`) and posts the reason; the park stands.
      * ``("passthrough", None)`` -- the command arrived alongside genuine
        guidance on a park with no replayable batch. No side effect.
    """
    park_reason = ctx.state.get(_pinned_keys.PARK_REASON)
    read = feedback.thread.comments if feedback.thread else ()
    batch = (
        _reconstruct_pending_fix_batch(ctx.gh, ctx.issue, ctx.pr, ctx.state, read)
        if park_reason in _messages._CONTINUE_PARK_REASONS
        else _models._no_fixing_feedback()
    )
    preserved = batch.all_items
    if preserved:
        _dev_session._drop_poisoned_dev_session(ctx.state)
        ctx.state.clear_park()
        log.info(
            "issue=#%s /orchestrator continue: replaying %d preserved feedback "
            "item(s) on a fresh dev session (park_reason=%s)",
            ctx.issue.number, len(preserved), park_reason,
        )
        return "replay", batch.merged_with(_carried_fresh_feedback(feedback))

    if all(
        _messages._is_bare_orchestrator_continue(comment)
        for comment in feedback.all_items
    ):
        # Settled, so the refusal is not re-posted every tick once the cursor is past the command.
        _feedback._settle_consumed_feedback(
            ctx.state, _commands_only(feedback),
        )
        if park_reason in _messages._CONTINUE_PARK_REASONS:
            message = (
                f"{config.HITL_MENTIONS} `/orchestrator continue`: no "
                "preserved PR-feedback batch is on file to replay for this "
                "park. Reply with the change to make, or relabel the issue, "
                "to proceed."
            )
        else:
            message = (
                f"{config.HITL_MENTIONS} `/orchestrator continue` needs your "
                "actual guidance here: this park is waiting on a real answer "
                "(an agent question, or a worktree it could not finish), not "
                "a generic continue. Reply with the specific change to make, "
                "or relabel the issue, to proceed."
            )
        _comments._post_issue_comment(ctx.gh, ctx.issue, ctx.state, message)
        return "refuse", None

    return "passthrough", None
