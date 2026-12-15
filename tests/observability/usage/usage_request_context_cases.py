# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Streams whose requests' context inputs move in known ways, written the way each CLI prints them.

Codex lines are appended to the captured native session log by an invocation launched after it; Claude and
Antigravity lines make up a whole stdout. Each run states its requests' context inputs, so a test reads back how the
collection says they moved, as a `(state, signed tokens or reason, boundaries)` shape.
"""

import json
from collections.abc import Mapping
from operator import add
from types import MappingProxyType
from typing import Any

from orchestrator.observability.usage.request_scan import MAX_METADATA_CHARS
from tests.observability.usage import (
    usage_claude_request_branches as branches,
    usage_claude_request_streams as stream,
    usage_codex_request_cases as codex,
)
from tests.support import agy_stream as agy

PROVISIONAL = "provisional"
UNKNOWN = "unknown"
MEASURED = "measured"
COMPACTION = "compaction"
MODEL_CHANGE = "model-change"
OPENED = ("opening", None, ())
NO_LEAD = (UNKNOWN, "no-lead-requests", ())
_COMPACTED = ((COMPACTION, 1),)
_CONVERSATION = "conversation_id"
_INIT = "init"
_STEP_UPDATE = "step_update"
Counts = tuple[int, ...]

# Codex: an invocation after the capture whose two requests a boundary between shrinks from 1,000 input tokens to
# 400 -- a compaction, or a rollback resetting the thread.
STARTED = codex.event(codex.TASK_STARTED, turn_id=codex.APPENDED_TURN)
COMPLETE = codex.event(codex.TASK_COMPLETE, turn_id=codex.APPENDED_TURN)
_SMALLER = (400, 100, 0, 5, 1, 405)


def _advanced(running: Counts, own: Counts) -> Counts:
    return tuple(map(add, running, own))


def _shrunk(boundary: str) -> tuple[str, ...]:
    """The invocation's two requests, `boundary` printed between them."""
    return (
        STARTED,
        codex.token_count(codex.NEXT_RUNNING, codex.NEXT_REQUEST),
        boundary,
        codex.token_count(_advanced(codex.NEXT_RUNNING, _SMALLER), _SMALLER),
        COMPLETE,
    )


_SUMMARY = MappingProxyType({"message": "a summary"})
_COMPACTED_LINE = codex.line("compacted", dict(_SUMMARY))
_ROLLED_BACK = codex.event("thread_rolled_back", num_turns=1)
_RESET = (("reset", 1),)
SHRINKING_RUNS = (
    ("a compaction", _shrunk(_COMPACTED_LINE), (MEASURED, -600, _COMPACTED)),
    ("a rollback", _shrunk(_ROLLED_BACK), (MEASURED, -600, _RESET)),
)
# The same invocation's thread and a child turn it starts, each settling two requests, interleaved: every request
# recorded under its turn before the report of it, as the CLI writes them, the child's running sum its own.
_THREAD_FIRST = (1000, 500, 0, 10, 2, 1010)
_THREAD_SECOND = (1300, 900, 0, 20, 4, 1320)
_CHILD_FIRST = (700, 0, 0, 30, 6, 730)
_CHILD_SECOND = (650, 600, 0, 40, 8, 690)
_THREAD_SUM = _advanced(codex.LAST_RUNNING, _THREAD_FIRST)
_THREAD_NEXT_SUM = _advanced(_THREAD_SUM, _THREAD_SECOND)
_CHILD_SUM = _advanced(_CHILD_FIRST, _CHILD_SECOND)
_PARENT = MappingProxyType({"parent_turn_id": codex.APPENDED_TURN})
_CHILD_STARTED = codex.event(codex.TASK_STARTED, turn_id=codex.CHILD_TURN, turn_attribution=dict(_PARENT))
_CHILD_MODEL = MappingProxyType({codex.TURN_ID: codex.CHILD_TURN, "model": "gpt-5.5-mini"})
_CHILD_CONTEXT = codex.line(codex.TURN_CONTEXT, dict(_CHILD_MODEL))
_CHILD_COMPLETE = codex.event(codex.TASK_COMPLETE, turn_id=codex.CHILD_TURN)


def _reported(turn: str, own: Counts, running: Counts) -> tuple[str, str]:
    """The usage record a request of `turn` writes, and the report of it beside its branch's running sum."""
    recorded = {codex.TURN_ID: turn, "usage": codex.counters(own)}
    report = codex.token_count(running, own)
    return codex.line("token_usage_record", recorded), report


INTERLEAVED_RUN = (
    STARTED,
    *_reported(codex.APPENDED_TURN, _THREAD_FIRST, _THREAD_SUM),
    _CHILD_STARTED,
    _CHILD_CONTEXT,
    *_reported(codex.CHILD_TURN, _CHILD_FIRST, _CHILD_FIRST),
    *_reported(codex.APPENDED_TURN, _THREAD_SECOND, _THREAD_NEXT_SUM),
    *_reported(codex.CHILD_TURN, _CHILD_SECOND, _CHILD_SUM),
    _CHILD_COMPLETE,
    COMPLETE,
)
THREAD_GROWN = (MEASURED, 300, ())
CHILD_SHRUNK = (MEASURED, -50, ())


# Claude: a message of 112 context-input tokens, then a second one each case varies -- one no closing report reached,
# one reporting no cache reads, one on another model, one after a compaction, one after a compaction of another session
# or of one too long to keep, and one naming another session than the process's, after a compaction of the process's
# session, or one too long to keep -- beside what the second is compared as. A compaction of another session bounds
# neither message, a session too long to keep is none this collection kept, and no comparison or boundary crosses two.
def message(
    message_id: str,
    counts: stream.Counts,
    *,
    model: str = stream.MODEL,
    **options: Any,
) -> tuple[str, ...]:
    """A lead-thread message's start and block, closed by its `message_delta` unless `closed` is False.

    `unreported` names a counter its usage leaves out, and `session` the session its block's frame names.
    """
    block = stream.usage(counts)
    unreported = options.get("unreported", "")
    block.pop(unreported, None)
    opened = stream.start(message_id, block, model=model)
    printed = stream.assistant(message_id, block, model=model, session_id=options.get("session"))
    if not options.get("closed", True):
        return opened, printed
    return opened, printed, stream.delta(message_id, counts[-1])


_FIRST = "msg_a"
_FIRST_COUNTS = (2, 100, 10, 5)
_FIRST_MESSAGE = message(_FIRST, _FIRST_COUNTS)
_GROWN_COUNTS = (2, 110, 20, 5)
_SHRUNK_COUNTS = (2, 30, 8, 5)
_SECOND = "msg_b"
_THIRD = "msg_c"
_BOUNDARY = MappingProxyType({stream.TYPE: "system", "subtype": "compact_boundary", "compact_metadata": {}})
_UNCLOSED = message(_SECOND, _GROWN_COUNTS, closed=False)
_NO_CACHE_READS = message(_SECOND, _GROWN_COUNTS, unreported=stream.CACHE_READ)
_ANOTHER_MODEL = message(_SECOND, _GROWN_COUNTS, model=stream.OTHER_MODEL)
_COMPACTED_MESSAGE = (stream.line(dict(_BOUNDARY)), *message(_SECOND, _SHRUNK_COUNTS))
_OTHER_SESSION = "22222222-2222-4222-8222-222222222222"
_TOO_LONG = MAX_METADATA_CHARS + 1
_LONG_MODEL = "m" * _TOO_LONG
_LONG_SESSION = "s" * _TOO_LONG
_IN_ANOTHER_SESSION = (
    stream.line({**_BOUNDARY, "session_id": stream.SESSION}),
    *message(_SECOND, _GROWN_COUNTS, session=_OTHER_SESSION),
)
_OTHER_SESSIONS_COMPACTION = (
    stream.line({**_BOUNDARY, "session_id": _OTHER_SESSION}),
    *message(_SECOND, _GROWN_COUNTS),
)
_LONG_SESSIONS_COMPACTION = (
    stream.line({**_BOUNDARY, "session_id": _LONG_SESSION}),
    *message(_SECOND, _GROWN_COUNTS),
)
_SESSIONS_APART = (UNKNOWN, "branch-unestablished", ())
_SECOND_MESSAGES = (
    ("left provisional", _UNCLOSED, (PROVISIONAL, 20, ())),
    ("reporting no cache reads", _NO_CACHE_READS, (UNKNOWN, "input-unknown", ())),
    ("on another model", _ANOTHER_MODEL, (UNKNOWN, "model-changed", ((MODEL_CHANGE, 1),))),
    ("after a compaction", _COMPACTED_MESSAGE, (MEASURED, -72, _COMPACTED)),
    ("after another session's compaction", _OTHER_SESSIONS_COMPACTION, (MEASURED, 20, ())),
    ("after a compaction of a session too long to keep", _LONG_SESSIONS_COMPACTION, (MEASURED, 20, ())),
    ("in another session", _IN_ANOTHER_SESSION, _SESSIONS_APART),
    ("in a session too long to keep", message(_SECOND, _GROWN_COUNTS, session=_LONG_SESSION), _SESSIONS_APART),
)
_ALONE = (UNKNOWN, "single-request", ())
# Each case as the whole stream it is printed in, its process's `init` first and its `result` last, with the lead
# thread's summary: the second message's change, unless that one is in a session the process's cannot be, which leaves
# the process's lead thread the first message alone.
SECOND_MESSAGES = tuple(
    (
        name,
        (stream.init(), *_FIRST_MESSAGE, *second, branches.terminal()),
        expected,
        _ALONE if expected == _SESSIONS_APART else expected,
    )
    for name, second, expected in _SECOND_MESSAGES
)
# A second message whose first frame names one model and whose next, carrying all its usage, names another: the first
# message's model and then one this collection keeps, or one too long to keep, which differs from any it kept; or
# another model and then the first message's. Each case with the model its first frame named, which the message keeps.
_TWO_MODEL_ORDERS = (
    ("another model", stream.MODEL, stream.OTHER_MODEL),
    ("a model too long to keep", stream.MODEL, _LONG_MODEL),
    ("another model, then the first message's", stream.OTHER_MODEL, stream.MODEL),
)
_THIRD_MESSAGE = message(_THIRD, _FIRST_COUNTS)


def _two_models(first: str, second: str, *later: str) -> tuple[str, ...]:
    """The first message, then a second whose frames name `first` and `second`, then `later`, as the whole stream."""
    named = (
        stream.assistant(_SECOND, None, model=first),
        stream.assistant(_SECOND, stream.usage(_GROWN_COUNTS), model=second),
        stream.delta(_SECOND, _GROWN_COUNTS[-1]),
    )
    return (stream.init(), *_FIRST_MESSAGE, *named, *later, branches.terminal())


# Each case alone, with the model its second message keeps, and followed by a third message on the first one's model:
# neither model is a model change, so the first and third messages compare with none counted between them.
TWO_MODELS = tuple(
    (name, _two_models(first, second), first, _two_models(first, second, *_THIRD_MESSAGE))
    for name, first, second in _TWO_MODEL_ORDERS
)
_UNESTABLISHED_MODEL = (UNKNOWN, "model-unestablished", ())
AROUND_TWO_MODELS = ((OPENED, _UNESTABLISHED_MODEL, _UNESTABLISHED_MODEL), (MEASURED, 0, ()), (112, 112))
# Subagents told apart only as far as the stream names them, each compaction keyed as a request naming its names is:
# two calls whose ids are too long to keep, naming no agent, are on no established branch; a call too long to keep is on
# the branch of the agent it names; and an agent naming no call is on its own, never the lead thread's around it.
_LONG_CALL = "x" * MAX_METADATA_CHARS
_FIRST_CALL = MappingProxyType({stream.PARENT: f"{_LONG_CALL}a"})
_SECOND_CALL = MappingProxyType({stream.PARENT: f"{_LONG_CALL}b"})
_WORKER = MappingProxyType({"agent_id": "worker"})
_LONG_CALL_WORKER = MappingProxyType({**_FIRST_CALL, **_WORKER})


def _compacted_subagent(names: Mapping[str, str], **bounded: str) -> tuple[str, ...]:
    """A subagent's two messages naming `names`, a compaction naming them -- `bounded` in their place -- between, its
    context input dropping by 1."""
    return (
        stream.assistant(_FIRST, stream.usage(), **names),
        stream.line({**_BOUNDARY, **names, **bounded}),
        stream.assistant(_SECOND, stream.usage(input_tokens=1), **names),
    )


_UNNAMED_CALLS = (
    stream.assistant(_FIRST, stream.usage(), **_FIRST_CALL),
    stream.assistant(_SECOND, stream.usage(_GROWN_COUNTS), **_SECOND_CALL),
)
_UNESTABLISHED_BRANCH = (UNKNOWN, "branch-unestablished", ())
_UNESTABLISHED_BRANCHES = (_UNESTABLISHED_BRANCH, _UNESTABLISHED_BRANCH)
_SUBAGENT_COMPACTED = (PROVISIONAL, -1, _COMPACTED)
_LONG_CALL_RUN = _compacted_subagent(_LONG_CALL_WORKER)
_LEAD_A = message("lead_a", stream.START_COUNTS)
_LEAD_B = message("lead_b", stream.START_COUNTS)
_WORKER_RUN = (*_LEAD_A, *_compacted_subagent(_WORKER), *_LEAD_B)
_LEAD_UNMOVED = (MEASURED, 0, ())
_WORKER_CHANGES = (OPENED, OPENED, _SUBAGENT_COMPACTED, _LEAD_UNMOVED)
_LONG_CALL_CHANGES = (OPENED, _SUBAGENT_COMPACTED)
# A subagent's message naming `opening`, then one whose frames name `first` and then `second`, the later one carrying
# all its usage: two calls, two agents, both at once, or a call or agent kept beside one too long to keep, in either
# order. Whose the second is stays unknown, so it is compared with nothing, and its attribution is one gap.
_CALL_A_ID = "call_a"
_CALL_A = MappingProxyType({stream.PARENT: _CALL_A_ID})
_CALL_B = MappingProxyType({stream.PARENT: "call_b"})
_AGENT_KEY = "agent_id"
_AGENT_A = MappingProxyType({_AGENT_KEY: "agent_a"})
_AGENT_B = MappingProxyType({_AGENT_KEY: "agent_b"})
_LONG_AGENT = MappingProxyType({_AGENT_KEY: f"{_LONG_CALL}a"})
_OTHER_LONG_AGENT = MappingProxyType({_AGENT_KEY: f"{_LONG_CALL}b"})
_LONG_CALLS = (MappingProxyType({**_FIRST_CALL, **_AGENT_A}), MappingProxyType({**_SECOND_CALL, **_AGENT_A}))
_CALL_AND_AGENT_A = MappingProxyType({**_CALL_A, **_AGENT_A})
_DISPUTES = (
    ("frames naming two calls", _CALL_A, _CALL_A, _CALL_B),
    ("frames naming two agents", _AGENT_A, _AGENT_A, _AGENT_B),
    ("a frame naming another call and agent at once", _CALL_AND_AGENT_A, _CALL_AND_AGENT_A, {**_CALL_B, **_AGENT_B}),
    ("a kept call, then one too long to keep", _CALL_A, _CALL_A, _SECOND_CALL),
    ("a call too long to keep, then a kept one", _CALL_A, _SECOND_CALL, _CALL_A),
    ("a kept agent, then one too long to keep", _AGENT_A, _AGENT_A, _LONG_AGENT),
)
_DISPUTED = (
    (
        name,
        (
            stream.assistant(_FIRST, stream.usage(), **opening),
            stream.assistant(_SECOND, None, **first),
            stream.assistant(_SECOND, stream.usage(_GROWN_COUNTS), **second),
        ),
        ((OPENED, _UNESTABLISHED_BRANCH), NO_LEAD),
        1,
    )
    for name, opening, first, second in _DISPUTES
)
# Two messages of call A, each naming its own agent -- two kept, the second on another model; a kept one and one too
# long to keep; or two too long to keep -- may be two subagents', so the second is compared with neither, and neither
# a model change nor the compaction naming call A alone between them is counted, though neither message's frames
# disagree.
_APART = (
    ("two agents", _AGENT_A, _AGENT_B, stream.OTHER_MODEL),
    ("a kept agent and one too long to keep", _AGENT_A, _LONG_AGENT, stream.MODEL),
    ("two agents too long to keep", _LONG_AGENT, _OTHER_LONG_AGENT, stream.MODEL),
)
_AGENTS_APART = tuple(
    (
        f"one call's messages naming {name}",
        (
            stream.assistant(_FIRST, stream.usage(), **_CALL_A, **first),
            stream.line({**_BOUNDARY, **_CALL_A}),
            stream.assistant(_SECOND, stream.usage(_GROWN_COUNTS), model=model, **_CALL_A, **second),
        ),
        ((OPENED, _UNESTABLISHED_BRANCH), NO_LEAD),
        0,
    )
    for name, first, second, model in _APART
)
# A message of agent A whose two frames name two calls too long to keep, which cannot be told apart: no conflict is
# shown, but it is on no branch it could be compared along.
_UNTOLD_CALLS = (
    stream.assistant(_FIRST, stream.usage(), **_AGENT_A),
    stream.assistant(_SECOND, None, **_LONG_CALLS[0]),
    stream.assistant(_SECOND, stream.usage(input_tokens=1), **_LONG_CALLS[1]),
)
# A compaction naming call A and another agent than call A's messages bounds neither of them.
_FOREIGN_COMPACTION = _compacted_subagent({**_CALL_A, **_AGENT_A}, **_AGENT_B)
# A lead-thread message, then one naming its agent by no string at all: that one is a subagent's, never the lead
# thread's, so the lead thread holds one message.
_UNSTRUNG_AGENT = (
    stream.assistant("lead", stream.usage()),
    stream.assistant("other", stream.usage(input_tokens=1), agent_id=0),
)
# The lead thread's message, one of another session on another model, then the first one's again: neither model change
# is the first session's, so its two messages compare with none counted between them.
_SESSION_BETWEEN = (
    *_FIRST_MESSAGE,
    *message(_SECOND, _GROWN_COUNTS, model=stream.OTHER_MODEL, session=_OTHER_SESSION),
    *_THIRD_MESSAGE,
)
_SESSION_BETWEEN_CHANGES = (OPENED, _SESSIONS_APART, _SESSIONS_APART)
# A message whose frames name the process's session and another, the second carrying all its usage, alone or after the
# lead thread's: it is on no established branch, so the lead thread summary neither counts it nor names its input.
_IN_TWO_SESSIONS = (
    stream.assistant(_SECOND, None, session_id=stream.SESSION),
    *message(_SECOND, _GROWN_COUNTS, session=_OTHER_SESSION),
)
_AFTER_TWO_SESSIONS = (*_FIRST_MESSAGE, *_IN_TWO_SESSIONS)
# Two messages of another session than the process's, naming no model: the model they are attributed is the process's,
# no model established for another session's request, so the second is compared with the first as on no model.
_BORROWED_MODELS = (
    *message(_FIRST, _FIRST_COUNTS, model=None, session=_OTHER_SESSION),
    *message(_SECOND, _GROWN_COUNTS, model=None, session=_OTHER_SESSION),
)
# Agent A's message on another model, then its call's hand-back on the first message's model, printed again naming a
# model too long to keep: the hand-back's model is in dispute, so no model change is counted before it.
_HANDBACK_FRAME = MappingProxyType(json.loads(branches.handback(branches.CALL, 7)))
_RESULT_KEY = "tool_use_result"
_REPEATED_HANDBACK = (
    branches.subagent(_FIRST, model=stream.OTHER_MODEL),
    stream.line(dict(_HANDBACK_FRAME)),
    stream.line({**_HANDBACK_FRAME, _RESULT_KEY: {**_HANDBACK_FRAME[_RESULT_KEY], "resolvedModel": _LONG_MODEL}}),
)
# Call A's messages naming no agent around one whose two frames name two agents too long to keep, which cannot be told
# apart nor taken for one: neither it nor the message after it is compared with anything, and no conflict is shown.
_UNTOLD_AGENTS = (
    stream.assistant(_FIRST, stream.usage(input_tokens=2), **_CALL_A),
    stream.assistant(_SECOND, None, **_CALL_A, **_LONG_AGENT),
    stream.assistant(_SECOND, stream.usage(input_tokens=1), **_CALL_A, **_OTHER_LONG_AGENT),
    stream.assistant(_THIRD, stream.usage(input_tokens=2), **_CALL_A),
)
_UNTOLD_CHANGES = (OPENED, _UNESTABLISHED_BRANCH, _UNESTABLISHED_BRANCH)
# Agent A's message, agent B's naming no model, then one naming no agent on another model: the model change is read
# from agent A's message, so it bounds no comparison with agent B's.
_CROSSED_MODELS = (
    branches.subagent(_FIRST, agent=_AGENT_A[_AGENT_KEY]),
    branches.subagent(_SECOND, agent=_AGENT_B[_AGENT_KEY], model=None),
    branches.subagent(_THIRD, agent=None, model=stream.OTHER_MODEL),
)
_CROSSED_CHANGES = (OPENED, _UNESTABLISHED_BRANCH, _UNESTABLISHED_MODEL)
# A message naming no agent and one naming an agent too long to keep, in either order, the second on another model:
# the model change is read from the two compared messages themselves, so it bounds their comparison.
_REFUSED_AGENT = _LONG_AGENT[_AGENT_KEY]
_OWN_CHANGES = (OPENED, (UNKNOWN, "model-changed", ((MODEL_CHANGE, 1),)))
_OWN_MODEL_CHANGES = tuple(
    (
        f"a model change from a message naming {name}",
        (
            branches.subagent(_FIRST, agent=first),
            branches.subagent(_SECOND, agent=second, model=stream.OTHER_MODEL),
        ),
        (_OWN_CHANGES, NO_LEAD),
        0,
    )
    for name, first, second in (
        ("no agent to one naming an agent too long to keep", None, _REFUSED_AGENT),
        ("an agent too long to keep to one naming no agent", _REFUSED_AGENT, None),
    )
)
# Agent A's message on another model, then its call's hand-back naming an agent too long to keep: the hand-back may be
# another subagent's, so it is compared with nothing and no model change is counted before it.
_HANDED_BACK = (UNKNOWN, "output-only", ())
_REFUSED_HANDBACK = (
    branches.subagent(_FIRST, model=stream.OTHER_MODEL),
    branches.handback(branches.CALL, 7, agent=_LONG_AGENT[_AGENT_KEY]),
)
# Each case with its samples' changes and the lead thread's, and how many attribution conflicts it counts.
_SUBAGENT_NAMES = (
    ("calls too long to keep, naming no agent", _UNNAMED_CALLS, (_UNESTABLISHED_BRANCHES, NO_LEAD), 0),
    ("a call too long to keep and its agent", _LONG_CALL_RUN, (_LONG_CALL_CHANGES, NO_LEAD), 0),
    ("an agent alone", _WORKER_RUN, (_WORKER_CHANGES, _LEAD_UNMOVED), 0),
    *_DISPUTED,
    *_AGENTS_APART,
    ("frames naming two calls too long to keep", _UNTOLD_CALLS, ((OPENED, _UNESTABLISHED_BRANCH), NO_LEAD), 0),
    ("a compaction naming another agent", _FOREIGN_COMPACTION, ((OPENED, (PROVISIONAL, -1, ())), NO_LEAD), 0),
    ("an agent named by no string", _UNSTRUNG_AGENT, ((OPENED, _UNESTABLISHED_BRANCH), _ALONE), 0),
    ("a hand-back naming an agent too long to keep", _REFUSED_HANDBACK, ((OPENED, _UNESTABLISHED_BRANCH), NO_LEAD), 0),
    ("a hand-back repeated with a model too long to keep", _REPEATED_HANDBACK, ((OPENED, _HANDED_BACK), NO_LEAD), 0),
    ("one message's frames naming two agents too long to keep", _UNTOLD_AGENTS, (_UNTOLD_CHANGES, NO_LEAD), 0),
    ("a model change read from another agent's message", _CROSSED_MODELS, (_CROSSED_CHANGES, NO_LEAD), 0),
    *_OWN_MODEL_CHANGES,
    ("a message of another session between two", _SESSION_BETWEEN, (_SESSION_BETWEEN_CHANGES, (MEASURED, 0, ())), 0),
    ("a lone message naming two sessions", _IN_TWO_SESSIONS, ((_SESSIONS_APART,), NO_LEAD), 0),
    ("a message naming two sessions after one", _AFTER_TWO_SESSIONS, ((OPENED, _SESSIONS_APART), _ALONE), 0),
    ("another session's messages naming no model", _BORROWED_MODELS, ((OPENED, _UNESTABLISHED_MODEL), NO_LEAD), 0),
)
# In a process naming no session: the lead thread's message, then one whose two frames name two sessions too long to
# keep, which cannot be told apart nor taken for one, so it is on no established branch and no lead request.
_IN_TWO_LONG_SESSIONS = (
    *_FIRST_MESSAGE,
    stream.assistant(_SECOND, None, session_id=f"{_LONG_CALL}a"),
    *message(_SECOND, _GROWN_COUNTS, session=f"{_LONG_CALL}b"),
)
# In a process naming no session: messages naming none around three of two sessions, the middle one on another model.
# Each model change is between two sessions, so neither is counted, nor bounds the lead thread's summary.
_CROSSED_SESSIONS = tuple(
    printed
    for message_id, crossed_model, session in (
        (_FIRST, stream.MODEL, None),
        ("msg_one", stream.MODEL, stream.SESSION),
        ("msg_two", stream.OTHER_MODEL, _OTHER_SESSION),
        ("msg_one_again", stream.MODEL, stream.SESSION),
        (_THIRD, stream.MODEL, None),
    )
    for printed in message(message_id, _FIRST_COUNTS, model=crossed_model, session=session)
)
_UNCHANGED = (MEASURED, 0, ())
_CROSSED_SESSION_CHANGES = (OPENED, _UNCHANGED, _SESSIONS_APART, _SESSIONS_APART, _UNCHANGED)
_NO_SESSION = stream.init(session_id=None)
_SESSIONLESS = (
    (
        "a message naming two sessions too long to keep",
        (_NO_SESSION, *_IN_TWO_LONG_SESSIONS),
        ((OPENED, _SESSIONS_APART), _ALONE),
        0,
    ),
    (
        "model changes between two sessions",
        (_NO_SESSION, *_CROSSED_SESSIONS),
        (_CROSSED_SESSION_CHANGES, _UNCHANGED),
        0,
    ),
)
# In a process naming a session too long to keep, which a message naming none is in, and its `result` naming it again:
# the lead thread's message, then one naming a kept session, on the first one's model or another, or naming none. A
# kept session is never the refused one, so the second is compared with nothing and is no lead request of the process,
# while two messages of the refused session are never taken to be one session's, as two naming it would not be.
_REFUSED_PROCESS = stream.init(session_id=_LONG_SESSION)
_REFUSED_PROCESS_END = branches.terminal(session_id=_LONG_SESSION)
_OF_REFUSED_PROCESS = (
    ("in a kept session", message(_SECOND, _GROWN_COUNTS, session=stream.SESSION), _ALONE),
    (
        "in a kept session on another model",
        message(_SECOND, _GROWN_COUNTS, model=stream.OTHER_MODEL, session=stream.SESSION),
        _ALONE,
    ),
    ("in the process's session", message(_SECOND, _GROWN_COUNTS), _SESSIONS_APART),
)
_REFUSED_PROCESS_CASES = tuple(
    (
        f"a message {name} after one, in a process of a session too long to keep",
        (_REFUSED_PROCESS, *_FIRST_MESSAGE, *second, _REFUSED_PROCESS_END),
        ((OPENED, _SESSIONS_APART), summary),
        0,
    )
    for name, second, summary in _OF_REFUSED_PROCESS
)
# Each case as the whole stream it is printed in, its process's `init` first, naming the process's session or none.
SUBAGENT_NAMES = (
    *(
        (name, (stream.init(), *lines), *expected)
        for name, lines, *expected in _SUBAGENT_NAMES
    ),
    *_SESSIONLESS,
    *_REFUSED_PROCESS_CASES,
)
# Call A's three messages, the second's frames naming call A on no model and then call B on another model, or naming a
# call too long to keep and then call A, the frame naming call B or A carrying all its usage; the third is call A's
# again. Literally, as serialized: the second keeps call A's place, and no boundary is counted on call A's branch.
_DISPUTED_FRAMES = (
    (
        "two calls",
        stream.assistant(_SECOND, None, model=None, **_CALL_A),
        stream.assistant(_SECOND, stream.usage(_GROWN_COUNTS), model=stream.OTHER_MODEL, **_CALL_B),
    ),
    (
        "a call too long to keep, then a kept one",
        stream.assistant(_SECOND, None, **_SECOND_CALL),
        stream.assistant(_SECOND, stream.usage(_GROWN_COUNTS), **_CALL_A),
    ),
)
DISPUTED_PLACES = tuple(
    (
        name,
        (
            stream.assistant(_FIRST, stream.usage(), **_CALL_A),
            *frames,
            stream.assistant(_THIRD, stream.usage(_GROWN_COUNTS), **_CALL_A),
        ),
    )
    for name, *frames in _DISPUTED_FRAMES
)
_STATE = "state"
_DISPUTED_CHANGE = MappingProxyType({_STATE: UNKNOWN, "reason": "branch-unestablished"})
_OPENING = MappingProxyType({_STATE: "opening"})
DISPUTED_PLACE_CHANGES = (_OPENING, _DISPUTED_CHANGE, _DISPUTED_CHANGE)
HELD_PLACES = ((_CALL_A_ID, 0), (_CALL_A_ID, 1), (_CALL_A_ID, 2))

# Antigravity: two steps of the stream's own conversation of 10 and 35 context-input tokens, the second settled only by
# a frame not marked completed, both on a model nothing names, or both naming no step type, beside what the second is
# compared as.
_STEP_USAGE = (
    {"input_tokens": 10, "output_tokens": 2, "cache_read_tokens": 0},
    {"input_tokens": 30, "output_tokens": 2, "cache_read_tokens": 5},
)
STEP_GROWN = (MEASURED, 25, ())
_UNNAMED_INIT = json.dumps({"event": _INIT, _CONVERSATION: agy.SESSION_ID, _INIT: {}})
_FIRST_STEP = agy.step(1, usage=_STEP_USAGE[0])
_SECOND_STEP = agy.step(2, usage=_STEP_USAGE[1])
_UNCONFIRMED = agy.step(2, state="ACTIVE", usage=_STEP_USAGE[1])
_UNCONFIRMED_RUN = (agy.init_event(), _FIRST_STEP, _UNCONFIRMED, agy.step(2))
_UNNAMED_RUN = (_UNNAMED_INIT, _FIRST_STEP, _SECOND_STEP)
_UNESTABLISHED = (UNKNOWN, "model-unestablished", ())
_UNTYPED_RUN = (
    agy.init_event(),
    agy.step(1, kind=None, usage=_STEP_USAGE[0]),
    agy.step(2, kind=None, usage=_STEP_USAGE[1]),
)
SECOND_STEPS = (
    ("settled by an unconfirmed frame", _UNCONFIRMED_RUN, (PROVISIONAL, 25, ())),
    ("on no named model", _UNNAMED_RUN, _UNESTABLISHED),
    ("naming no step type", _UNTYPED_RUN, (UNKNOWN, "kind-unestablished", ())),
)
# A second step whose first frame names it a response and whose completing one, carrying its usage, a helper
# generation or a step type too long to keep, which differs from any kept.
_OPENED_STEPS = (agy.init_event(), _FIRST_STEP, agy.step(2, state="ACTIVE"))
_UNKEPT_KIND = "k" * _TOO_LONG
_AS_CHECKPOINT = agy.step(2, kind="checkpoint", usage=_STEP_USAGE[1])
_AS_UNKEPT_KIND = agy.step(2, kind=_UNKEPT_KIND, usage=_STEP_USAGE[1])
TWO_KINDS = (
    ("a helper generation", (*_OPENED_STEPS, _AS_CHECKPOINT)),
    ("a step type too long to keep", (*_OPENED_STEPS, _AS_UNKEPT_KIND)),
)
# A subagent conversation the lead thread's tool step spawns, whose two steps of 50 and 40 context-input tokens
# interleave with the lead thread's two.
_CHILD = "child-conversation"
_CHILD_INPUTS = (50, 40)
CHILD_STEP_SHRUNK = (MEASURED, -10, ())
_SPAWNED = MappingProxyType({_CONVERSATION: _CHILD, "type_name": "explorer"})
_SPAWNS = MappingProxyType({"subagents": [dict(_SPAWNED)]})
_SPAWN = agy.step(2, kind="tool", subagent_info=dict(_SPAWNS))
_CHILD_MODEL_INIT = MappingProxyType({"model": agy.MODEL})
_CHILD_INIT = json.dumps({"event": _INIT, _CONVERSATION: _CHILD, _INIT: dict(_CHILD_MODEL_INIT)})


def _child_step(index: int) -> str:
    usage = {"input_tokens": _CHILD_INPUTS[index], "output_tokens": 1, "cache_read_tokens": 0}
    frame = {"step_index": index, "step_type": "agent_response", "state": "DONE", "usage": usage}
    return agy.event(_STEP_UPDATE, conversation_id=_CHILD, **frame)


SUBAGENT_STEPS = (
    agy.init_event(),
    _FIRST_STEP,
    _SPAWN,
    _CHILD_INIT,
    _child_step(0),
    agy.step(3, usage=_STEP_USAGE[1]),
    _child_step(1),
    agy.event("result", conversation_id=_CHILD, status=agy.SUCCESS, response="found"),
)
# Steps naming no conversation: in a process naming none at all, its result included, they are its own, known by their
# index within it and compared along its lead thread, while after a subagent's spawn they may be any conversation's,
# so they are on no established branch.
_UNNAMED_FRAME = MappingProxyType({"step_type": "agent_response", "state": "DONE"})
_PROCESS_INIT = json.dumps({"event": _INIT, _INIT: dict(_CHILD_MODEL_INIT)})
# Steps 1 and 2 of the process naming none, and steps 3 and 4 after the spawn, each pair of 10 and 35 tokens.
_UNNAMED_USAGE = (*_STEP_USAGE, *_STEP_USAGE)
_UNNAMED_STEPS = tuple(
    agy.event(_STEP_UPDATE, step_index=index, usage=usage, **_UNNAMED_FRAME)
    for index, usage in enumerate(_UNNAMED_USAGE, 1)
)
_UNNAMED_RUN_STEPS = _UNNAMED_STEPS[:2]
_AFTER_SPAWN = _UNNAMED_STEPS[2:]
_UNNAMED_RESULT = agy.event("result", status=agy.SUCCESS, response=agy.ANSWER)
_UNNAMED_RUN = (_PROCESS_INIT, *_UNNAMED_RUN_STEPS, _UNNAMED_RESULT)
_SPAWN_RUN = (
    agy.init_event(),
    _FIRST_STEP,
    _SPAWN,
    _CHILD_INIT,
    _child_step(0),
    *_AFTER_SPAWN,
    agy.terminal(),
)
_CONVERSATION_STEP = "conversation-step"
_PROCESS_STEP = "process-step"
_UNNAMED_READ = ((OPENED, STEP_GROWN), STEP_GROWN)
_UNNAMED_IDS = (_PROCESS_STEP, _PROCESS_STEP)
_SPAWN_CHANGES = (OPENED, OPENED, _UNESTABLISHED_BRANCH, _UNESTABLISHED_BRANCH)
_SPAWN_IDS = (_CONVERSATION_STEP, _CONVERSATION_STEP, _PROCESS_STEP, _PROCESS_STEP)
_SPAWN_READ = (_SPAWN_CHANGES, (UNKNOWN, "single-request", ()))
# Each whole stream, with its samples' changes and the lead thread's, and each sample's identity kind.
UNPLACED_STEPS = (
    ("in a process naming no conversation", _UNNAMED_RUN, _UNNAMED_READ, _UNNAMED_IDS),
    ("after a subagent's spawn", _SPAWN_RUN, _SPAWN_READ, _SPAWN_IDS),
)
