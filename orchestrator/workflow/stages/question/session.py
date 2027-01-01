# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What keeps a multi-turn Q&A on one agent, and what it is fed each round.

Which comments count as a reply, how many of them one round answers, and which
prompt a round gets are in `docs/state-machine.md#_handle_question-label-question`
("`_handle_question`"). A notice whose post came back with no id to record is in
no ledger, so above the ledger's floor it is read like any comment.
"""
from __future__ import annotations

import re
import sys
from collections.abc import Callable

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import authored_by_us, filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    conversation_prompts as _conversation_prompts,
    locked_session as _locked_session,
    prompt_context as _prompt_context,
)
from orchestrator.workflow.stages.question import models as _models, state as _state

_QUESTION_PINS = _locked_session.SessionPins(
    agent_key=_state._QUESTION_AGENT_KEY,
    session_key=_state._QUESTION_SESSION_KEY,
)

# A whole notice of this stage: mentions of any handles, then one of the five as
# its writer lays it out, then the trailer, which a notice whose free part already
# carries the marker goes without. What each free part may be is in the section
# the module links.
_QUOTED_REST = r"[^\n]*(?:\n> [^\n]*)*"
_LISTED = r"- `(?:[^\n`]|(?<=\\)`)*`"
_FILES = rf"{_LISTED}(?:\n{_LISTED})*(?:\n- \.\.\. \(\d+ more\))?"
_LEFT_TAIL = re.escape(_state._NOTICE_LEFT_TAIL)
_LEFT = rf"{re.escape(_state._NOTICE_LEFT)}\d+{_LEFT_TAIL}"
_LABEL = re.escape(f"_{_state._DIAGNOSTICS_LABEL}")
_CODE = r"-?\d+"
_EXITED = "|".join((
    rf"{_LABEL} exit code:_ {_CODE}",
    rf"{_LABEL} subprocess exit code:_ (?:{_CODE}|not captured \(the run timed out and was killed\))"
    + re.escape(" \u00b7 _orchestrator's normalized failure code:_ ") + _CODE,
))
_DIAGNOSED = rf"\n\n{_LABEL} stderr \(last 1KB\):_\n\n> {_QUOTED_REST}\n\n(?:{_EXITED})"
_SHAPES = "|".join((
    rf"{_LEFT}\n\n{_FILES}",
    rf"{re.escape(_state._NOTICE_TIMED_OUT)}\d+{re.escape(_state._NOTICE_TIMED_OUT_TAIL)}",
    rf"{re.escape(_state._NOTICE_SILENT)}(?:{_DIAGNOSED})?",
    rf"{re.escape(_state._NOTICE_RESPONDED)}> {_QUOTED_REST}",
    re.escape(_state._NOTICE_COMMITTED),
))
_NOTICE = re.compile(
    rf"(?:@\S+ )+(?:{_SHAPES})(?:\n\n{re.escape(_comments._ORCH_COMMENT_MARKER)})?",
)


def _read_question_session(state: PinnedState) -> _locked_session.LockedSession:
    """Return the locked question-agent identity for an issue.

    An issue that pins no question agent reads the current decomposer command
    with no session id.
    """
    return _locked_session.read_locked_session(
        state, _QUESTION_PINS, _locked_session.configured_decomposer(),
    )


def _consume_new_human_replies(
    gh: GitHubClient, issue: Issue, state: PinnedState
) -> list | None:
    """Return the new trusted replies one follow-up can quote, oldest first and
    the first whatever its length, staging the consume watermark past the
    newest of them.

    Staged ahead of the run, so the park a timed-out or failed run earns carries
    it too. It is a first mark: a resume that needs the full prompt stages its
    own, at the newest reply that prompt delivers (`_build_question_resume_prompt`).

    Returns None when nothing new arrived. Neither an untrusted reply nor a
    comment `_replies_in` takes for ours is in the batch, and one standing above
    its newest stays above the mark, as do the replies that do not fit
    (`_deliverable`).
    """
    new_comments = _replies_in(gh, issue, state, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID))
    if not new_comments:
        return None
    batch = _deliverable(
        new_comments,
        _conversation_prompts._build_question_followup_prompt,
        _conversation_prompts._ARGUMENT_BYTES,
    )
    _read_through(state, batch)
    return batch


def _build_first_round_question_prompt(run: _models._QuestionRun) -> str:
    """Assemble the prompt an agent with no cached context needs: the issue
    body and title plus the trusted conversation so far.

    The watermark is carried past every trusted comment of the thread, including
    any the excerpt's bound cut from this prompt: on a first round the thread
    is the question's history, not replies owed an answer. The conversation and
    the mark come from one read: a comment landing between two reads would be
    shown and left above the mark, or the reverse.
    """
    thread = list(run.issue.get_comments())
    _read_through(run.state, filter_trusted(thread))
    return _conversation_prompts._build_question_prompt(
        run.spec, run.issue, _prompt_context._thread_text(thread),
        config.default_repo_specs(),
    )


def _replies_in(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    after_id: int | None,
    thread: list | None = None,
) -> list:
    """The trusted comments above `after_id`, of `thread` or a fresh read, that are not ours.

    Ours is a comment the ledger names, or, below the oldest id a full ledger
    holds, one our own login wrote whose whole body reads as a notice of this stage's and carries
    the marker. What is left out as the pinned comment is `comments_after`'s rule.
    """
    posted_here = _comments._orchestrator_ids(state)
    floor = min(posted_here) if len(posted_here) >= _comments._ORCH_COMMENT_ID_CAP else 0
    return [
        reply
        for reply in filter_trusted(
            gh.comments_after(issue, after_id, state_comment_id=state.comment_id, comments=thread),
        )
        if reply.id not in posted_here and not (
            reply.id < floor
            and authored_by_us(reply, bot_login=gh.bot_login)
            and _NOTICE.fullmatch(reply.body or "")
            and _comments._ORCH_COMMENT_MARKER in reply.body
        )
    ]


def _deliverable(
    replies: list,
    rendered: Callable[[list], str],
    room: int,
    chars: int = sys.maxsize,
) -> list:
    """The oldest of `replies` whose `rendered` text stays within `room` bytes and `chars` characters, the first always.

    The first is taken whatever its length, or a reply too long for the bounds
    would hold the issue on it for good. Each later one is taken only while
    the batch still fits both, and the first that does not ends the batch, so
    what is left over is the newer end of the thread and the watermark can stop
    below all of it.
    """
    taken = replies[:1]
    for reply in replies[1:]:
        text = rendered([*taken, reply])
        if len(text) > chars or len(text.encode()) > room:
            break
        taken.append(reply)
    return taken


def _read_through(state: PinnedState, replies: list) -> None:
    """Ratchet the consume watermark past the newest of `replies`, if any."""
    if not replies:
        return
    newest = max(reply.id for reply in replies)
    prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if not isinstance(prior, int) or newest > prior:
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, newest)


def _build_question_resume_prompt(
    run: _models._QuestionRun,
    new_comments: list,
    question_session_id: str | None,
) -> str:
    """Assemble the resume prompt for a human reply.

    A live session gets the follow-up quoting `new_comments`, where that stays
    one argument. Any other resume gets the full question prompt, built off its
    own read of the thread: the replies from the first of `new_comments` on are
    taken again from that read, delivered oldest first as far as the bounds
    allow (`_deliverable`), and the watermark is staged at the newest one
    delivered, so the replies left over are read by a later round.
    """
    if question_session_id is not None:
        follow_up = _conversation_prompts._build_question_followup_prompt(new_comments)
        if len(follow_up.encode()) <= _conversation_prompts._ARGUMENT_BYTES:
            return follow_up
    thread = list(run.issue.get_comments())
    unread = [
        reply
        for reply in _replies_in(run.gh, run.issue, run.state, None, thread)
        if reply.id >= new_comments[0].id
    ]
    shown = _deliverable(
        [_prompt_context._quote_comment_line(reply) for reply in unread],
        _prompt_context._SECTION_SEP.join,
        # The bytes one argument leaves the replies, a byte short: what it
        # leaves beside the prompt built around a one-character one, under the
        # heading they go under.
        _conversation_prompts._ARGUMENT_BYTES - len(
            _conversation_prompts._build_question_prompt(
                run.spec, run.issue, " ", config.default_repo_specs(), 1,
            ).encode(),
        ),
        _prompt_context._EXCERPT_CHARS,
    )
    if shown:
        run.state.set(
            _pinned_keys.LAST_ACTION_COMMENT_ID, unread[len(shown) - 1].id,
        )
    return _conversation_prompts._build_question_prompt(
        run.spec,
        run.issue,
        _prompt_context._SECTION_SEP.join(
            filter(None, [
                _prompt_context._thread_text(
                    [comment for comment in thread if comment not in unread], sys.maxsize,
                ),
                *shown,
            ]),
        )[-_prompt_context._EXCERPT_CHARS:],
        config.default_repo_specs(),
        len(_prompt_context._SECTION_SEP.join(shown)),
    )
