# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What this stage reads as unread feedback, and when that batch has settled.

The rescan reads the in_review cursors, never the `pending_fix_*` bookmarks: the
bookmarks are the replay source a `/orchestrator continue` needs, and consuming
them here would spend them on the ordinary tick. Which cursor each surface is
read past, what each filter leaves out, and which readers a settlement moves,
and when, are in `docs/state-machine.md#_handle_fixing-label-workflowfixing`.
"""
from __future__ import annotations

from datetime import UTC, datetime

from github.Issue import Issue

from orchestrator import config
from orchestrator.github import client as _client, comments as _trust, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_settlement as _delivery_settlement,
    prompt_delivery as _prompt_delivery,
    report_consumed_values as _consumed,
    report_delivery_state as _delivery_state,
    report_record_state as _record_state,
    run_grant_request as _run_grant_request,
    thread_delivery as _thread_delivery,
)
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot
from orchestrator.workflow.engine.prompt_context import IssueRequirements
from orchestrator.workflow.engine.prompt_inputs import Comment
from orchestrator.workflow.stages.fixing import models as _models
from orchestrator.workflow.stages.in_review import (
    surfaces as _in_review_surfaces,
    watermarks as _in_review_watermarks,
)

# The excerpt bound this stage does not have. `_build_pr_comment_followup`
# quotes every item it is handed, so a record taken under a limit would name an
# omission the prompt never made -- and its reader would then stop below an
# item the prompt quoted and hand it back as fresh feedback next tick.
_UNBOUNDED_EXCERPT = None

# What the delivery owner answers for an item nobody here wrote and nothing
# here refuses: admitted, under no reason of ours. Anything else is an item
# the settlement would decline to advance a reader for, so it may not reach a
# prompt either.
_ADMITTED = (True, None)


def _unclaimed(comments, state) -> list:
    """The items of one IssueComment surface a developer may be handed, trusted authors' alone and in id order.

    Left out are orchestrator comments, by id AND by the hidden body marker
    (`engine/comments` says why both); the pinned record, by identity, since
    neither reaches it; and a bare `/orchestrator add-agent-runs`, which is a
    control rather than feedback.
    """
    orchestrator_ids = _comments._orchestrator_ids(state)
    unread = [
        comment
        for comment in comments
        if comment.id not in orchestrator_ids
        and comment.id != state.comment_id
        and _comments._ORCH_COMMENT_MARKER not in (comment.body or "")
        and not _run_grant_request._is_bare_command(comment)
    ]
    return _trust.filter_trusted(sorted(unread, key=lambda comment: comment.id))


def _reviewed(read) -> list:
    """One review surface's unread items a developer prompt may quote.

    Asked of the DELIVERY owner's own classifier rather than of the trust
    gate beside it, for the reason the docs section the module links gives, and
    with no retained ids on either surface.
    """
    frozen = Comment.read_all(read)
    return [
        found for found in sorted(frozen, key=lambda seen: seen.id)
        if _prompt_delivery.classify_review_trust(found) == _ADMITTED
    ]


def _rescan_fixing_feedback(
    gh: _client.GitHubClient, issue: Issue, pr, state,
) -> _models._FixingFeedback:
    """Rescan the four PR-feedback surfaces for comments past the in_review watermarks.

    Everything the batch owes the issue thread comes off one read of it, taken
    ahead of the pull request's and kept whole on the batch, beside the bound
    `thread_delivery.known_through_both` gives the two reads.
    """
    thread = IssueRequirements.read(issue, state)
    conversation = Comment.read_all(_in_review_surfaces._unread_pr_conversation(gh, pr, state))
    return _models._FixingFeedback(
        issue_thread=_unclaimed(
            _in_review_surfaces._unread_issue_thread(
                gh, issue, state, comments=thread.comments,
            ),
            state,
        ),
        pr_conversation=_unclaimed(conversation, state),
        review_comments=_reviewed(gh.pr_inline_comments_after(
            pr, state.get("pr_last_review_comment_id"),
        )),
        review_summaries=_reviewed(gh.pr_reviews_after(
            pr, state.get("pr_last_review_summary_id"),
        )),
        thread=thread,
        known_through=_thread_delivery.known_through_both(
            gh,
            issue,
            thread.comments,
            conversation,
            state.get(_pinned_keys.PR_LAST_COMMENT_ID),
            state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
            *_thread_delivery.DeliveredThread.read(state).recorded(),
            *_comments._orchestrator_ids(state),
        ),
    )


def _fixing_debounce_open(
    feedback: _models._FixingFeedback, replay_batch,
) -> bool:
    """True while the quiet window is still open: hold the resume until no
    comment has landed for `IN_REVIEW_DEBOUNCE_SECONDS`.

    A human mid-thought posts three comments in a minute, and resuming on the
    first would spend the session on a fragment. The freshest timestamp controls
    the gate, so a newer comment extends the wait, and one without a usable
    timestamp does not block the resume. An accepted `/orchestrator continue`
    (`replay_batch` set) skips the wait entirely -- it is a deliberate
    operator signal, not chatter to debounce.
    """
    if replay_batch is not None:
        return False
    now = datetime.now(UTC)
    latest_ts: datetime | None = None
    for feedback_item in feedback.all_items:
        ts = _in_review_watermarks._comment_created_at(feedback_item)
        if ts is None:
            continue
        if latest_ts is None or ts > latest_ts:
            latest_ts = ts
    return (
        latest_ts is not None
        and (now - latest_ts).total_seconds() < config.IN_REVIEW_DEBOUNCE_SECONDS
    )


def _consumed_delivery(
    state, feedback: _models._FixingFeedback,
) -> PromptDeliverySnapshot:
    """The delivery record of this batch, which the pairs it settles are derived from (`delivery_settlement`).

    `issue_watermark_field` is what tells that owner which cursor this stage's
    issue-space reading answers to. Without it a batch carrying issue-thread
    replies and no PR comment would leave `pr_last_comment_id` behind, and the
    next tick could read those replies back as unread feedback.

    The requirements revision is not recorded here: the resume writes that
    baseline itself, off the very read this batch was cut from.
    """
    return _prompt_delivery.create_prompt_delivery_snapshot(
        issue_comments=feedback.issue_thread,
        pr_conversation_comments=feedback.pr_conversation,
        inline_review_comments=feedback.review_comments,
        review_summaries=feedback.review_summaries,
        max_chars=_UNBOUNDED_EXCERPT,
        retained_ids=frozenset(_comments._orchestrator_ids(state)),
        state=state,
        state_comment_id=state.comment_id,
        issue_watermark_field=_pinned_keys.PR_LAST_COMMENT_ID,
        known_through=feedback.known_through,
    )


def _read_by_an_owed_report(state, feedback: _models._FixingFeedback) -> bool:
    """Whether an owed report counts this whole batch as already put in front of a dev.

    True where the batch would move no reader past the pairs the record froze,
    a PR comment above the scan's own bound (`known_through`) included: the
    readers are held back until its report is published, so "unread" does
    not mean "nobody has seen it" while that report is owed.

    False where no record stands. A debt held as a park flag alone has no
    watermarks to compare, and what its run settled went into the park's own
    write, so this batch is fresh. A record whose group is empty answers False
    too: it names no reader to compare.

    With no record that reads, one this issue still CLAIMS answers True: read
    as an absence it would pay a second developer to answer feedback the first
    one already answered.
    """
    recorded = (
        _delivery_state.read_delivered_report(state)
        or _record_state.read_pending_report(state)
    )
    if recorded is None:
        return (
            _delivery_state.carries_delivered_report(state)
            or _record_state.carries_pending_report(state)
        )
    if not recorded.watermarks:
        return False
    answered = _pinned_state.PinnedState(
        comment_id=state.comment_id, state_data=dict(state.state_data),
    )
    _consumed.advance_consumed(answered, recorded.watermarks)
    return not _delivery_settlement.consumed_pairs(_consumed_delivery(answered, feedback), answered)


def _settle_consumed_feedback(
    state, feedback: _models._FixingFeedback,
) -> None:
    """Settle this batch in memory; `delivery_settlement.settle` says which readers move over it, and how far."""
    _delivery_settlement.settle(_consumed_delivery(state, feedback), state)
