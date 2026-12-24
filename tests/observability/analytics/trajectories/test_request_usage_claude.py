# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A Claude run's `request_usage` as a trajectory record stores it, beside everything the record already carried."""

import json
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.observability.analytics import sink as analytics_sink
from orchestrator.observability.analytics.trajectories import models as trajectory_limits
from orchestrator.observability.usage import (
    request_compactions as compactions,
    request_coverage as coverage,
    request_scan,
    trajectory as usage_trajectory,
)
from orchestrator.settings import agent_backends
from tests.observability.analytics.trajectories import (
    request_usage_cases as cases,
    trajectories_test_support as support,
)
from tests.observability.usage import (
    usage_claude_request_branches as branches,
    usage_claude_request_streams as stream,
    usage_claude_stream_capture as capture,
    usage_request_cases as request_cases,
)

_REQUEST_USAGE = "request_usage"
_COVERAGE = "coverage"
_SAMPLES = "samples"
_CONTEXT = "context"
_SESSION_ID = "session_id"
_STDOUT_KEY = "stdout"
_STATUS = "status"
_OUTPUT = "output_tokens"
_STDOUT = capture.SUBAGENT_RUN_STDOUT
_RAW_KEYS = frozenset((
    "input_tokens", _OUTPUT, "thinking_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
    "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens",
))
# Text the captured run's tool calls, tool output, hand-back, and answer carry, and its scratch path.
_PRIVATE = ("wc -l notes.txt", "3 notes.txt", "[Subagent hand-back]", "calc.py is 32 bytes", "/workspace")
_REQUEST = "request"
_FINAL = "final"
_DELTA = (_FINAL, "message-delta")
# Each captured request: its id, its scope, and its status and the report that settled it.
_REQUESTS = (
    ("msg_lead_0", _REQUEST, *_DELTA),
    ("msg_sub_0", _REQUEST, _FINAL, "model-usage"),
    (f"handback:{capture.SUBAGENT_CALL}", "request-output", _FINAL, "handback"),
    ("msg_lead_1", _REQUEST, *_DELTA),
    ("msg_lead_2", _REQUEST, *_DELTA),
)
_SETTLED = ("id", "scope", _STATUS, "settlement")
_CHECKPOINT_SCOPES = ("lead-thread", "model")
# The lead thread's three messages, the subagent's and the hand-back between them left out.
_LEAD_CHANGE = MappingProxyType({"state": "measured", "tokens": 2569})
# A run interrupted mid-message: its one message started and never closed, and no result ended the run.
_OPENED = stream.message("msg_a", 1)[:-1]
_INTERRUPTED = "\n".join((stream.init(), *_OPENED))
# The main capture beside a line the JSON decoder refuses although it parses: the run parsers refuse the stream.
_REFUSED = f"{capture.MAIN_RUN_STDOUT}\n{request_cases.REFUSED_LINE}"
_TIMELINE = frozenset(("run_usage", "turns", "output"))
# What the baseline record gains from the collection: the captured run's measured zero, and nothing else of it.
_MEASURED_ZERO = MappingProxyType({
    compactions.COMPACTION_COUNT: 0,
    compactions.COMPACTION_COVERAGE: compactions.COMPLETE,
})
# The main capture with its context compacted twice: once right after `init`, and once more before its `result`.
_BOUNDARY = branches.compact_boundary()
_INIT_LINE, *_MAIN_LINES, _RESULT_LINE = capture.MAIN_RUN_STDOUT.split("\n")
_COMPACTED = "\n".join((
    _INIT_LINE,
    _BOUNDARY,
    *_MAIN_LINES,
    _BOUNDARY,
    _RESULT_LINE,
))
# One boundary printed twice, the replay leaving its session out, where only the closing `result` names the session.
_REPLAYED_UUID = "9844efea-01a0-4dd2-a947-1721c25855a6"
_REPLAYED = "\n".join((
    stream.init(session_id=None),
    branches.compact_boundary(uuid=_REPLAYED_UUID, session_id=stream.SESSION),
    branches.compact_boundary(uuid=_REPLAYED_UUID),
    branches.terminal(),
))
_COMPACTION = "compaction"
_COMPACTIONS = (
    ("two boundaries", _COMPACTED, (_COMPACTION, _COMPACTION)),
    ("one boundary replayed leaving its session out", _REPLAYED, (_COMPACTION,)),
)
# A lone message whose frames name the process's session and another: no request is established as the lead thread's,
# so the summary a record keeps through any budget cut names no input of it.
_BLOCK = stream.usage()
_SPLIT_MESSAGE = "msg_split"
_TWO_SESSIONS = "\n".join((
    stream.init(),
    stream.start(_SPLIT_MESSAGE, _BLOCK),
    stream.assistant(_SPLIT_MESSAGE, _BLOCK, session_id=stream.SESSION),
    stream.assistant(_SPLIT_MESSAGE, _BLOCK, session_id="other-session"),
    stream.delta(_SPLIT_MESSAGE, 1),
    branches.terminal(),
))
_NO_LEAD = MappingProxyType({"lead_requests": 0, "change": {"state": "unknown", "reason": "no-lead-requests"}})
# The process's own message between two whose frames name another session than the process's: those two are no requests
# of its lead thread, so the summary names its own message alone, though theirs grew by 10 tokens between them.
_RUN_SESSION = "11111111-1111-4111-8111-111111111111"
_FOREIGN_SESSION = "22222222-2222-4222-8222-222222222222"
_OWN_MESSAGE = "msg_own"
_OWN_INPUT = 42
_FOREIGN_INPUT = 12
_AROUND_OWN_MESSAGES = (
    stream.assistant("msg_foreign_0", _BLOCK, session_id=_FOREIGN_SESSION),
    stream.delta("msg_foreign_0", 1),
    stream.assistant(_OWN_MESSAGE, stream.usage(input_tokens=_OWN_INPUT), session_id=_RUN_SESSION),
    stream.delta(_OWN_MESSAGE, 1),
    stream.assistant("msg_foreign_1", stream.usage(input_tokens=_FOREIGN_INPUT), session_id=_FOREIGN_SESSION),
    stream.delta("msg_foreign_1", 1),
)
_AROUND_OWN = "\n".join((
    stream.init(session_id=_RUN_SESSION),
    *_AROUND_OWN_MESSAGES,
    branches.terminal(session_id=_RUN_SESSION),
))
# The same messages in a run launched to resume the process's session, whose `init` and `result` name none: the
# session it resumed is the process's, so the other session's messages are still no requests of its lead thread.
_RESUMED_AROUND_OWN = MappingProxyType({
    _STDOUT_KEY: "\n".join((
        stream.init(session_id=None),
        *_AROUND_OWN_MESSAGES,
        branches.terminal(session_id=None),
    )),
    _SESSION_ID: _RUN_SESSION,
    "resume_session_id": _RUN_SESSION,
})
# In such a run, a message naming a session too long to keep, then the process's own naming none: the first names a
# session apart from the one the run resumed, so its sample names no session and it is no request of the lead thread,
# while the second is in the session the run resumed.
_REFUSED_BESIDE_RESUMED = MappingProxyType({
    _STDOUT_KEY: "\n".join((
        stream.init(session_id=None),
        stream.assistant("msg_refused", _BLOCK, session_id="s" * (request_scan.MAX_METADATA_CHARS + 1)),
        stream.delta("msg_refused", 1),
        stream.assistant(_OWN_MESSAGE, stream.usage(input_tokens=_OWN_INPUT)),
        stream.delta(_OWN_MESSAGE, 1),
        branches.terminal(session_id=None),
    )),
    _SESSION_ID: _RUN_SESSION,
    "resume_session_id": _RUN_SESSION,
})
_OWN_END = MappingProxyType({
    "id": _OWN_MESSAGE,
    _SESSION_ID: _RUN_SESSION,
    "model": stream.MODEL,
    _STATUS: _FINAL,
    "context_input_tokens": 152,
})
_OWN_ALONE = MappingProxyType({
    "lead_requests": 1,
    "first": dict(_OWN_END),
    "last": dict(_OWN_END),
    "change": {"state": "unknown", "reason": "single-request"},
})
# A run launched to resume one session whose stream names another: its record names the session it resumed, and the
# summary names the stream's, so a cut record still shows its requests are another session's than the one it names.
_STREAM_SESSION_MESSAGE = "msg_stream_session"
_RESUMED_INTO_ANOTHER = MappingProxyType({
    _STDOUT_KEY: "\n".join((
        stream.init(session_id=_FOREIGN_SESSION),
        *stream.message(_STREAM_SESSION_MESSAGE, 1),
        branches.terminal(session_id=_FOREIGN_SESSION),
    )),
    _SESSION_ID: _RUN_SESSION,
    "resume_session_id": _RUN_SESSION,
})
_STREAM_SESSION_END = MappingProxyType({
    **_OWN_END,
    "id": _STREAM_SESSION_MESSAGE,
    _SESSION_ID: _FOREIGN_SESSION,
    "context_input_tokens": 112,
})
_STREAM_SESSION_ALONE = MappingProxyType({
    **_OWN_ALONE,
    "first": dict(_STREAM_SESSION_END),
    "last": dict(_STREAM_SESSION_END),
})
_AROUND_OWN_SESSIONS = (_FOREIGN_SESSION, _RUN_SESSION, _FOREIGN_SESSION)
# Each run with the session each sample of a whole record names, and the summary a whole and a cut record keep.
_NO_OTHER_LEAD = (
    (
        "a lone message naming two sessions",
        MappingProxyType({_STDOUT_KEY: _TWO_SESSIONS}),
        ((stream.SESSION,), dict(_NO_LEAD)),
    ),
    (
        "another session's messages around the process's",
        MappingProxyType({_STDOUT_KEY: _AROUND_OWN}),
        (_AROUND_OWN_SESSIONS, dict(_OWN_ALONE)),
    ),
    (
        "another session's messages around the resumed session's",
        _RESUMED_AROUND_OWN,
        (_AROUND_OWN_SESSIONS, dict(_OWN_ALONE)),
    ),
    (
        "a message of a session too long to keep before the resumed session's",
        _REFUSED_BESIDE_RESUMED,
        ((None, _RUN_SESSION), dict(_OWN_ALONE)),
    ),
    (
        "a resumed run whose stream names another session",
        _RESUMED_INTO_ANOTHER,
        ((_FOREIGN_SESSION,), dict(_STREAM_SESSION_ALONE)),
    ),
)
_UNFINISHED = (
    ("failed", MappingProxyType({"exit_code": 1, "timed_out": False})),
    ("timed out", MappingProxyType({"exit_code": -9, "timed_out": True})),
)


def _settled(request_usage: dict) -> tuple[tuple[object, ...], ...]:
    return tuple(request_cases.picked(sample, *_SETTLED) for sample in request_usage[_SAMPLES])


def _untimed(record: dict) -> dict:
    """A written record without the moment it was written."""
    return {name: field_value for name, field_value in record.items() if name != "ts"}


def _measured_zero(records: list[dict]) -> list[dict]:
    """`records` without the moment each was written, each stating the measured zero a collection adds."""
    return [{**_untimed(written), **_MEASURED_ZERO} for written in records]


def _marker_kinds(record: dict) -> tuple[str, ...]:
    return tuple(marker["kind"] for marker in record[_REQUEST_USAGE]["markers"])


def _turn_outputs(record: dict) -> dict[int, int]:
    return {turn["turn"]: turn[_OUTPUT] for turn in record["turns"]}


def _linked_outputs(request_usage: dict) -> dict[int, int]:
    return {sample["trajectory_turn"]: sample[_OUTPUT] for sample in request_usage[_SAMPLES]}


class ClaudeRequestUsageRecordTest(support.RecordAgentExitTrajectorySupport):
    """One tracked Claude exit writes its requests beside the trajectory, and changes nothing else the record says."""

    def test_record_carries_the_captured_requests(self) -> None:
        # The captured subagent run: one sample per request in the common shape, each with its scope, its status, and
        # the report that settled it, its totals as checkpoints of their own scope, its lead thread's context change,
        # and no text of the run.
        request_usage = self._written_records(stdout=_STDOUT)[0][_REQUEST_USAGE]
        self.assertEqual(_settled(request_usage), _REQUESTS)
        for sample in request_usage[_SAMPLES]:
            self.assertLessEqual(set(sample), cases.SAMPLE_KEYS)
            self.assertLessEqual(set(sample["raw"]), _RAW_KEYS)
        self.assertEqual(request_usage[_COVERAGE][_STATUS], coverage.INCOMPLETE)
        scopes = tuple(checkpoint["scope"] for checkpoint in request_usage["checkpoints"])
        self.assertEqual(scopes, _CHECKPOINT_SCOPES)
        self.assertEqual(request_usage["context"]["change"], dict(_LEAD_CHANGE))
        serialized = json.dumps(request_usage)
        for private in _PRIVATE:
            with self.subTest(private=private):
                self.assertNotIn(private, serialized)

    def test_record_keeps_everything_else(self) -> None:
        # The run usage and its costs, the turns, and the timeline are exactly what the run writes with no request
        # collected, the baseline record gaining only the compaction count and its coverage, and each sample links the
        # turn holding its own settled output.
        collected = self._written_records(stdout=_STDOUT)
        with patch.object(usage_trajectory, "parse_agent_request_usage", return_value=None):
            uncollected = self._written_records(stdout=_STDOUT)
        record = _untimed(collected[0])
        request_usage = record.pop(_REQUEST_USAGE)
        self.assertEqual(record, _untimed(uncollected[0]))
        baseline = [_untimed(written) for written in collected[1]]
        self.assertEqual(baseline, _measured_zero(uncollected[1]))
        self.assertEqual(collected[1][0]["cost_usd"], capture.SUBAGENT_RUN_COST_USD)
        self.assertEqual(_linked_outputs(request_usage), _turn_outputs(record))

    def test_each_boundary_is_one_compaction(self) -> None:
        # Each boundary is counted once on the baseline record, as the trajectory's own markers hold it.
        for name, stdout, kinds in _COMPACTIONS:
            with self.subTest(name):
                trajectory, (baseline,) = self._written_records(stdout=stdout, session_id=stream.SESSION)
                self.assertEqual(_marker_kinds(trajectory), kinds)
                self.assertEqual(support.compactions_stated(baseline), (len(kinds), compactions.COMPLETE))

    def test_other_sessions_are_no_lead(self) -> None:
        # The record keeps every sample, or none of them, and either way a summary of the process's own lead requests
        # alone: no message whose frames name two sessions, nor one naming another session than the process's -- the
        # one its stream names, or else the one it resumed -- each endpoint naming its session beside the record's. A
        # sample names its own session, else the process's; one naming a session too long to keep names none, never
        # the one the run resumed.
        for name, run, expected in _NO_OTHER_LEAD:
            with self.subTest(name):
                whole = self._written_records(**run)[0]
                with patch.object(trajectory_limits, "TRAJECTORY_RECORD_BUDGET", 1):
                    cut = self._written_records(**run)[0][_REQUEST_USAGE]
                self.assertNotIn(_SAMPLES, cut)
                self.assertEqual(whole[_SESSION_ID], run.get(_SESSION_ID, support.SESSION_ID))
                self.assertEqual(
                    tuple(request_cases.column(whole[_REQUEST_USAGE][_SAMPLES], _SESSION_ID)),
                    expected[0],
                )
                self.assertEqual(whole[_REQUEST_USAGE][_CONTEXT], expected[1])
                self.assertEqual(cut[_CONTEXT], expected[1])

    def test_unfinished_runs_keep_their_requests(self) -> None:
        # What the process printed is its own whether or not it finished or returned a session id.
        for name, ending in _UNFINISHED:
            with self.subTest(name):
                record = self._written_records(
                    stdout=_INTERRUPTED, backend=agent_backends.CLAUDE, session_id=None, **ending,
                )
                self.assertNotIn(_SESSION_ID, record[0])
                request_usage = record[0][_REQUEST_USAGE]
                self.assertEqual(len(request_usage[_SAMPLES]), 1)
                self.assertEqual(request_usage[_COVERAGE][_STATUS], coverage.INCOMPLETE)

    def test_refused_stream_links_no_turn(self) -> None:
        # The run parsers refuse the stream, so the record carries no turns and no timeline: its requests are kept,
        # every one of them, and none names a turn the record does not have.
        with self.assertLogs(analytics_sink.log, level="ERROR"):
            record = self._written_records(stdout=_REFUSED)[0]
        self.assertTrue(record["stream_refused"])
        self.assertFalse(_TIMELINE & set(record))
        samples = record[_REQUEST_USAGE][_SAMPLES]
        self.assertEqual(len(samples), len(capture.MAIN_RUN_MESSAGES))
        linked = [sample for sample in samples if "trajectory_turn" in sample]
        self.assertEqual(linked, [])
