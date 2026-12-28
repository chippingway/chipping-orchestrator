# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What keeps a multi-turn Q&A on one agent, and what it is fed each round.

A question thread can run for many ticks, and each helper here exists because
something between two rounds is allowed to change underneath it. The configured
`DECOMPOSE_AGENT` can be flipped, so the spec that actually ran is pinned and
read back rather than re-resolved, under this stage's own keys, by the reader
every role's lock shares (`engine/locked_session.py`). The issue thread can
gain an untrusted reply, so the consume filter drops those before they can
steer the agent OR advance the watermark. And the CLI can hand back no session
id, which is why both prompt builders sit together: the resume degrades to the
full first-round prompt in that case, because a followup handed to a fresh
agent would arrive with no issue body to answer against.

The reads here advance the watermark only past what a prompt was built from.
The park a run ends on carries it further only through the stage's own notices,
never past a comment written while the agent was out (`park_watermarks`), so a
human's comment from that window is still above the mark on the next tick --
and so, whenever one is, is the notice that landed over it. That is why the
consume filter drops the stage's own comments as well, by the id the ledger
recorded at the post -- the same evidence that walk reads. Not by login, since
a token shared with a human's account would swallow that human's real replies
as bot noise; and not by the marker, which that human, or any other, can quote
or paste back. A post that came back with no id to record is read like any
comment: nothing knows it as ours, and a park, bounded or not, then leaves the
mark where it was.

The ledger is bounded, though, and a backlog answered one park at a time
leaves a notice above the mark per park, so the oldest of them can be evicted
while still above it. Below the oldest id a full ledger holds, then, a comment
our login wrote is ours as well where the whole of it reads as one of this
stage's notices, and it carries the marker, which survives eviction: mentions,
then one of the five as its writer lays it out, free parts in the only shape
the writer gives them (an answer as quoted lines, a stderr tail as quoted lines
closed by one of the two exit-code lines, dirty files as list items of one
quoted path each), then at most the trailer. That is the one stretch where the
ledger can no longer say. The mentions are any handles at all, since the ones
configured can change while a conversation waits, and a notice keeps those it
went out with. Where the marker sits does not decide it, since a notice quoting
an answer that carries the marker gets no trailer of its own, while a human can
end a question on one; a comment carrying anything a notice does not -- a
question written after a pasted notice, or between its quote and its trailer
-- is a reply there, whatever marker it carries. Above that floor the ledger
alone decides. The pinned comment
is left out by the id the state was read from, as the walk leaves it out, so a
reply quoting the pinned-state marker is still a reply; only a state read from
no comment falls back to that marker.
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

# The question stage's own pair: a separate lock from any decomposing session
# on the same issue, though it borrows the decomposer's configured agent.
_QUESTION_PINS = _locked_session.SessionPins(
    agent_key=_state._QUESTION_AGENT_KEY,
    session_key=_state._QUESTION_SESSION_KEY,
)

# A whole notice of this stage: any mentions, then one of the five as its
# writer lays it out -- the fixed wording, the count two of them carry, and
# what the other free parts can be: the answer and the stderr tail each a run
# of quoted lines, the stderr's between the label line and one of the two
# exit-code lines `agent_diagnostics` writes, and the dirty files a run of
# list items, each a path in backticks with any it carries escaped, the last
# perhaps the count of those left out -- then the trailer, which a notice
# whose free part already carries the marker goes without.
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

    `spec` is the full configured command string the next run will use.
    Callers persist it verbatim BEFORE invoking `run_agent` so a fresh spawn
    that yields no `session_id` (CLI hiccup, empty `-o` file) still records
    the role identity and a later `DECOMPOSE_AGENT` env flip cannot retarget
    the next awaiting-human resume at a different backend. An issue that has
    never spawned a question agent reads the current decomposer command with
    no session id; any pinned session id but None is kept.
    """
    return _locked_session.read_locked_session(
        state, _QUESTION_PINS, _locked_session.configured_decomposer(),
    )


def _consume_new_human_replies(
    gh: GitHubClient, issue: Issue, state: PinnedState
) -> list | None:
    """Return new issue-thread comments since the last park, advancing the
    consume watermark past them.

    Returns None when nothing new arrived (caller returns without writing
    state). Mirrors `_resume_developer_on_human_reply`: the watermark advances
    BEFORE the spawn so a crashed / timed-out resume still records the comments
    as consumed (the agent did see them via the followup prompt).

    Untrusted authors are dropped up front: the live resume path feeds these
    comments straight into `_build_question_followup_prompt`, so with
    `ALLOWED_ISSUE_AUTHORS` set an outsider's reply must not steer the question
    agent NOR advance the consumed watermark. Only trusted comments are
    consumed, so an outsider reply trailing a trusted one is left unconsumed
    rather than persisted as the watermark; an all-untrusted batch leaves
    nothing to act on and is treated as "no new reply". The stage's own
    comments are dropped the same way, so a notice standing above the mark
    over a reply written mid-run is neither answered nor counted as one.

    The batch is as many, oldest first, as a follow-up quoting them stays one
    argument a command line takes (`_deliverable`); the rest stay above the
    mark for the next tick.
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

    The conversation is rendered from one read of the thread, and the
    watermark is carried past every trusted comment that read held, including
    any the excerpt's bound cut from this prompt: on a first round the thread
    is the question's history, not replies owed an answer. The park the run
    ends on moves the mark only through the stage's own notices, so without
    this a later tick would hand those comments over again. That takes in a
    comment quoting the pinned-state marker, which no prompt's history shows:
    with no pinned comment yet, nothing could tell it from one here, while
    every later read knows the pinned comment by its id and would take it for
    a reply. Passing the stage's own comments as well loses nothing, since no
    read takes them for replies. One read is what keeps the two agreeing: a
    comment landing between two reads would be shown and left above the mark,
    or the reverse.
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
    holds, one our own login wrote that reads as a notice of this stage's; the pinned comment is
    left out by the id `state` was read from (the module docstring says why
    each).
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

    When we have a live session to resume, the brief follow-up prompt is
    enough -- the agent already has the issue body / title / prior
    conversation cached in its session state. Without a session id (the prior
    tick's CLI hiccup left `question_session_id` empty), `_run_agent_tracked`
    starts a fresh agent that has no cached context, so a followup-only prompt
    would arrive without an issue body, title, or prior conversation and the
    agent would have nothing to answer against. Switch to the full question
    prompt in that case, so the recovery spawn sees the trusted thread a
    first-tick run would. A live session is resumed on that prompt too when
    its batch is one reply too long for a follow-up quoting it whole to stay
    one argument: the full prompt's excerpt cuts it, so the session is shown
    only the reply's tail, and the reply still counts as read.

    That prompt is built off its own read of the thread, and its conversation
    is one excerpt under the usual bound, cut again from its head where the
    whole prompt would outgrow one argument. So the replies the round answers
    are taken again from that read -- the consumed batch and anything written
    since -- and delivered oldest first, as many as both cuts leave whole
    (`_deliverable`): within the excerpt's characters, and within the bytes
    one argument has left beside the rest of the prompt. The first goes
    whatever its length, by its tail where it alone is longer. They go last,
    after the rest of the trusted thread, quoted as a follow-up quotes them,
    under a heading that marks them as what the round answers, outside the
    excerpt's characters: an allowlist of humans alone keeps none of our
    notices in that history to show where an earlier round ended. The byte
    cut reaches them and their heading only after that rest and the issue
    body's tail have given way for them (`reserved`), so a body leaving them
    too little room is cut instead; the replies left over are not shown at
    all, and the watermark is moved back to the newest reply delivered, so
    they are read from the next tick on, on whichever prompt each builds.

    The rest of the thread is history, replies an earlier round delivered
    among them: a recovery's agent is fresh and remembers none of it, and a
    live session resumed here already holds it. What is done once is handing
    a reply over as one to answer, and the history is not that.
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
