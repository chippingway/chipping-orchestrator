# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What keeps a multi-round discussion on one agent, and what each round is fed.

Reading the replies and consuming them are deliberately separate calls, so a
tick that finds a reply and does not act on it leaves the answer waiting. What
each round shape is asked, and when what it read is recorded, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    conversation_prompts as _conversation_prompts,
    locked_session as _locked_session,
    prompt_context as _prompt_context,
)
from orchestrator.workflow.stages.discussion import models as _models, state as _state

# An empty recorded id reads as no session: otherwise a plan would count as
# attributable (`plan_pr._attributable_plan`) to a conversation with no name.
_DISCUSSION_PINS = _locked_session.SessionPins(
    agent_key=_state._DISCUSSION_AGENT_KEY,
    session_key=_state._DISCUSSION_SESSION_KEY,
    empty_session_is_none=True,
)


def _locked_discussion_session(state: PinnedState) -> _locked_session.LockedSession:
    """The agent this discussion is locked to, or the configured decomposer where none is pinned."""
    return _locked_session.read_locked_session(
        state, _DISCUSSION_PINS, _locked_session.configured_decomposer(),
    )


def _new_trusted_replies(
    run: _models._DiscussionRun, thread: tuple | None = None,
) -> list:
    """Replies posted since the watermark that a round may be opened on.

    `thread` is the snapshot a full-context round was already assembled from; a
    caller with none to offer has the thread read here.
    """
    watermark = run.state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if thread is None:
        thread = run.gh.comments_after(run.issue, watermark)
    posted_here = _comments._orchestrator_ids(run.state)
    return [
        comment
        for comment in filter_trusted(thread)
        if _unread_reply(comment, watermark, posted_here)
    ]


def _unread_reply(comment, watermark, posted_here: set[int]) -> bool:
    """True for a comment past `watermark` that nothing marks as the orchestrator's own.

    The watermark is re-applied rather than assumed because a snapshot handed
    in is not cut at it, and a round may have read part of one already. A
    park's own notice stands above the watermark (`parks._park_discussion`), so
    one not recognized here could be answered as a reply on the next tick.
    """
    if watermark is not None and comment.id <= watermark:
        return False
    body = getattr(comment, "body", None) or ""
    return not (
        comment.id in posted_here or _comments._ORCH_COMMENT_MARKER in body
    )


def _consume_replies(run: _models._DiscussionRun, replies: list) -> None:
    """Stage the watermark at the newest of `replies`.

    An empty set leaves the watermark alone: inventing a ceiling for it would
    mean guessing at a comment id that does not exist.
    """
    if not replies:
        return
    run.state.set(
        _pinned_keys.LAST_ACTION_COMMENT_ID,
        max(reply.id for reply in replies),
    )


def _build_round_prompt(
    run: _models._DiscussionRun,
    session: _locked_session.LockedSession,
    replies: list | None,
) -> _models._DiscussionPrompt:
    """Assemble what the round is asked, and what asking it has consumed."""
    if replies and session.session_id:
        return _models._DiscussionPrompt(
            text=_conversation_prompts._build_discussion_followup_prompt(
                replies, _state._plan_path(run.issue.number),
            ),
            consumed=tuple(replies),
        )
    return _build_full_context_prompt(run)


def _build_full_context_prompt(
    run: _models._DiscussionRun,
) -> _models._DiscussionPrompt:
    """Rebuild the conversation for a round that resumes no session."""
    thread = tuple(run.gh.comments_after(run.issue, None))
    return _models._DiscussionPrompt(
        text=_conversation_prompts._build_discussion_prompt(
            run.spec,
            run.issue,
            _prompt_context._thread_text(
                thread, retained_ids=_comments._orchestrator_ids(run.state),
            ),
            config.default_repo_specs(),
            _state._plan_path(run.issue.number),
        ),
        consumed=tuple(_new_trusted_replies(run, thread)),
    )
