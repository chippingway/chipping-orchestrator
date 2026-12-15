# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How each request's context input moved along its own branch, and over a run's lead thread.

Every case drives a real collector -- Codex over its native session log, Claude and Antigravity over their stdout --
on a captured or hand-written stream, and reads back what the collection serializes: each sample's `context_change`
and the `context` summary beside the coverage. The Claude capture pins both literally, as the serialized format; the
other cases compare each change as its `(state, signed tokens or reason, boundaries)` shape.
"""

import unittest
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from orchestrator.observability.usage import request_agy, request_claude, request_coverage as coverage
from tests.observability.usage import (
    usage_agy_stream_capture as agy_capture,
    usage_claude_request_branches as branches,
    usage_claude_request_streams as stream,
    usage_claude_stream_capture as claude_capture,
    usage_codex_native_capture as codex_capture,
    usage_codex_request_cases as codex,
    usage_request_cases as cases,
    usage_request_context_cases as runs,
)
from tests.support import agy_stream as agy

_INPUT = "context_input_tokens"
_FIRST = "first"
_LAST = "last"
_STATE = "state"
_TOKENS = "tokens"
_ID = "id"
_FINAL = "final"
_MODEL = "model"
_SESSION_ID = "session_id"
_SOURCE_KIND = "source_kind"
_SAMPLE_CHANGE = "context_change"
_SUMMARY_CHANGE = "change"
_CONFLICTING = coverage.SUBAGENT_ATTRIBUTION_CONFLICTING
_PLACE = ("parent_tool_use_id", "branch_order")
_SINGLE = (runs.UNKNOWN, "single-request", ())
_OPENED_ALONE = (runs.OPENED,)
_FRESH_GROWN = (runs.MEASURED, 1000, ())
_FRESH_CHANGES = (runs.OPENED, (runs.MEASURED, 0, ()), _FRESH_GROWN)
_FRESH_INPUTS = (12000, 13000)
_RESUMED_INPUTS = (14000, 14000)
_SWITCH_BOUNDARIES = ((runs.COMPACTION, 1), (runs.MODEL_CHANGE, 1))
_SWITCHED = (runs.UNKNOWN, "model-changed", _SWITCH_BOUNDARIES)
_SWITCH_CHANGES = (runs.OPENED, _SWITCHED)
_SWITCHED_INPUTS = (15000, 15500)
_SHRUNK_INPUTS = (1000, 400)
_INTERLEAVED = (runs.OPENED, runs.OPENED, runs.THREAD_GROWN, runs.CHILD_SHRUNK)
_THREAD_INPUTS = (1000, 1300)
# The Claude main capture, literally: three messages growing by 281 and then 112 tokens of context input.
_MAIN_OPENING = MappingProxyType({_STATE: "opening"})
_MAIN_SECOND = MappingProxyType({_STATE: runs.MEASURED, _TOKENS: 281})
_MAIN_THIRD = MappingProxyType({_STATE: runs.MEASURED, _TOKENS: 112})
# Each endpoint names the session the capture's `init` names, the one a reader joins another run's record on.
_MAIN_SESSION = "7d4c1e52-3b0a-4f6e-9a18-5c2e0b9d3f71"
_MAIN_FIRST = MappingProxyType({
    _ID: "msg_main_0", _SESSION_ID: _MAIN_SESSION, _MODEL: claude_capture.MODEL, "status": _FINAL, _INPUT: 21517,
})
_MAIN_LAST = MappingProxyType({
    _ID: "msg_main_2", _SESSION_ID: _MAIN_SESSION, _MODEL: claude_capture.MODEL, "status": _FINAL, _INPUT: 21910,
})
_MAIN_SUMMARY = MappingProxyType({
    "lead_requests": 3,
    _FIRST: dict(_MAIN_FIRST),
    _LAST: dict(_MAIN_LAST),
    _SUMMARY_CHANGE: {_STATE: runs.MEASURED, _TOKENS: 393},
})
# The subagent capture: the lead thread's three messages around the subagent's message and its hand-back.
_OUTPUT_ONLY = (runs.UNKNOWN, "output-only", ())
_LEAD_GROWN = (runs.MEASURED, 2569, ())
_LEAD_SECOND = (runs.MEASURED, 2426, ())
_LEAD_THIRD = (runs.MEASURED, 143, ())
_SUBAGENT_RUN = (runs.OPENED, runs.OPENED, _OUTPUT_ONLY, _LEAD_SECOND, _LEAD_THIRD)
_LEAD_INPUTS = (19576, 22145)
_CALL = claude_capture.SUBAGENT_CALL
_UNSUMMARIZED = (None, None)
# Literally, as serialized: a message or step whose frames named two models or two step types.
_MODEL_UNESTABLISHED = MappingProxyType({_STATE: runs.UNKNOWN, "reason": "model-unestablished"})
_KIND_UNESTABLISHED = MappingProxyType({_STATE: runs.UNKNOWN, "reason": "kind-unestablished"})
# Antigravity: the captured fresh run's one step and its resume's, the guide's response step beside its helper
# generation, and the hand-written lead thread's two steps around a subagent's.
_AGY_FRESH_INPUTS = (6827, 6827)
_AGY_RESUMED_INPUTS = (7072, 7072)
_KIND_CHANGED = (runs.UNKNOWN, "kind-changed", ())
_GUIDE_CHANGES = (runs.OPENED, _KIND_CHANGED)
_GUIDE_INPUTS = (18415, 116)
_SUBAGENT_STEPS = (runs.OPENED, runs.OPENED, runs.STEP_GROWN, runs.CHILD_STEP_SHRUNK)
_STEP_INPUTS = (10, 35)


def _shape(change: Mapping[str, Any]) -> tuple[Any, ...]:
    """A serialized context change as its state, its signed tokens or the reason it has none, and its boundaries."""
    detail = change.get(_TOKENS, change.get("reason"))
    boundaries = change.get("boundaries", {})
    return change.get(_STATE), detail, tuple(sorted(boundaries.items()))


def _read(collection: cases.Collected) -> tuple[Any, ...]:
    """Each sample's change in the order the collection holds them, then the lead thread's, and its two inputs."""
    changes = tuple(_shape(sample["context_change"]) for sample in collection.samples)
    summary = collection.context
    ends = (summary.get(_FIRST, {}), summary.get(_LAST, {}))
    inputs = tuple(end.get(_INPUT) for end in ends)
    return changes, _shape(summary.get(_SUMMARY_CHANGE, {})), inputs


def _claude(*lines: str) -> cases.Collected:
    return cases.Collected(request_claude.collect("\n".join(lines)).to_dict())


def _agy(*lines: str) -> cases.Collected:
    stdout = "\n".join((*lines, agy.terminal()))
    return cases.Collected(request_agy.collect(stdout).to_dict())


class CodexContextTest(unittest.TestCase):
    """A Codex thread's requests are compared along the invocation's own lines, a child turn's apart from them."""

    def test_a_fresh_run_and_its_resume(self) -> None:
        # Each invocation opens at its own first request, compared with nothing, and summarizes its lead thread.
        fresh = codex.collected(codex_capture.FRESH)
        resumed = codex.collected(codex_capture.RESUMED)
        self.assertEqual(_read(fresh), (_FRESH_CHANGES, _FRESH_GROWN, _FRESH_INPUTS))
        self.assertEqual(_read(resumed), (_OPENED_ALONE, _SINGLE, _RESUMED_INPUTS))
        # Both name one session, so a reader compares the resume's opening with the fresh run's last request on the
        # same model: 1,000 tokens more, which the fresh run's answer, the resume's prompt, or both may account for,
        # never told apart.
        opening = resumed.context[_FIRST]
        self.assertEqual(opening[_MODEL], fresh.context[_LAST][_MODEL])
        samples = (*fresh.samples, *resumed.samples)
        self.assertEqual({sample[_SESSION_ID] for sample in samples}, {codex_capture.SESSION_ID})
        # A resume no request settled usage for has no request to summarize.
        self.assertEqual(codex.collected(codex_capture.FAILED).context, {})

    def test_a_model_switch_compacts_before_it(self) -> None:
        # The resume compacts the thread on the model it had, then answers on the new one: the two are not compared.
        collection = codex.collected(codex_capture.SWITCHED)
        self.assertEqual(_read(collection), (_SWITCH_CHANGES, _SWITCHED, _SWITCHED_INPUTS))

    def test_a_boundary_shrinks_the_context(self) -> None:
        # The change across a compaction or a rollback counts it, on the request and over the lead thread alike.
        for name, lines, shrunk in runs.SHRINKING_RUNS:
            with self.subTest(name):
                collection = codex.appended(*lines)
                self.assertEqual(_read(collection), ((runs.OPENED, shrunk), shrunk, _SHRUNK_INPUTS))
                self.assertEqual(collection.status, coverage.COMPLETE)

    def test_a_child_turn_is_a_branch_of_its_own(self) -> None:
        # The thread's second request is compared with its first across the child's, and the child's with its own.
        collection = codex.appended(*runs.INTERLEAVED_RUN)
        parents = cases.column(collection.samples, "parent_turn_id")
        self.assertEqual(parents, [None, codex.APPENDED_TURN, None, codex.APPENDED_TURN])
        self.assertEqual(_read(collection), (_INTERLEAVED, runs.THREAD_GROWN, _THREAD_INPUTS))
        self.assertEqual(collection.status, coverage.COMPLETE)


class ClaudeContextTest(unittest.TestCase):
    """A Claude lead thread's messages are compared in the order it printed them, each subagent call's apart."""

    def test_the_main_capture_grows_by_message(self) -> None:
        collection = _claude(claude_capture.MAIN_RUN_STDOUT)
        changes = [sample["context_change"] for sample in collection.samples]
        self.assertEqual(changes, [_MAIN_OPENING, _MAIN_SECOND, _MAIN_THIRD])
        self.assertEqual(collection.context, dict(_MAIN_SUMMARY))

    def test_a_subagent_keeps_its_own_branch(self) -> None:
        # The subagent's message opens its own branch between the lead thread's, and its hand-back observes an output
        # alone, which no context input is compared with.
        collection = _claude(claude_capture.SUBAGENT_RUN_STDOUT)
        calls = cases.column(collection.samples, "parent_tool_use_id")
        self.assertEqual(calls, [None, _CALL, _CALL, None, None])
        self.assertEqual(_read(collection), (_SUBAGENT_RUN, _LEAD_GROWN, _LEAD_INPUTS))

    def test_what_a_second_message_is_compared_as(self) -> None:
        for name, lines, expected, summary in runs.SECOND_MESSAGES:
            with self.subTest(name):
                collected = _read(_claude(*lines))
                self.assertEqual(collected[:2], ((runs.OPENED, expected), summary))

    def test_a_subagent_is_known_by_its_names(self) -> None:
        # A subagent naming neither a call nor an agent the collection kept, or two of either, is compared with nothing,
        # and a compaction or model change bounds only the subagent, and the session, its names could be.
        for name, lines, changes, conflicts in runs.SUBAGENT_NAMES:
            with self.subTest(name):
                named = _claude(*lines)
                self.assertEqual(_read(named)[:2], changes)
                self.assertEqual(named.reasons.get(_CONFLICTING, 0), conflicts)

    def test_a_disputed_message_holds_its_place(self) -> None:
        # A message two calls' frames named keeps its place in the order of the call it kept without being that call's,
        # so neither it nor the next message there is compared with anything, and the model only the other call's frame
        # named is no model change on that branch.
        for name, lines in runs.DISPUTED_PLACES:
            with self.subTest(name):
                disputed = _claude(stream.init(), *lines)
                placed = [cases.picked(sample, *_PLACE) for sample in disputed.samples]
                self.assertEqual(placed, list(runs.HELD_PLACES))
                self.assertEqual(cases.column(disputed.samples, _SAMPLE_CHANGE), list(runs.DISPUTED_PLACE_CHANGES))
                self.assertEqual(disputed.markers, [])

    def test_a_message_naming_two_models(self) -> None:
        # Its sample keeps the model its first frame named, but neither is established for it, so it is compared with
        # no other message and the lead thread's summary names no model for it; neither is a model change.
        for name, lines, kept, followed in runs.TWO_MODELS:
            with self.subTest(name):
                collection = _claude(*lines)
                self.assertEqual(collection.samples[1][_MODEL], kept)
                self.assertEqual(
                    (collection.samples[1][_SAMPLE_CHANGE], collection.context[_SUMMARY_CHANGE]),
                    (_MODEL_UNESTABLISHED,) * 2,
                )
                self.assertNotIn(_MODEL, collection.context[_LAST])
                self.assertEqual(_read(_claude(*followed)), runs.AROUND_TWO_MODELS)

    def test_a_run_of_subagent_requests_alone(self) -> None:
        collection = _claude(stream.init(), branches.task_started(), branches.subagent("msg_sub"))
        self.assertEqual(_read(collection), (_OPENED_ALONE, runs.NO_LEAD, _UNSUMMARIZED))
        self.assertEqual(collection.context["lead_requests"], 0)


class AntigravityContextTest(unittest.TestCase):
    """An Antigravity conversation's steps are compared in the order the stream completed them, a subagent's apart."""

    def test_a_fresh_run_and_its_resume(self) -> None:
        # A resumed process prints only its own steps, so its one step opens it: the conversation's earlier input is
        # the fresh run's record's to give, joined on the conversation both name.
        fresh = _agy(*agy_capture.FRESH_RUN)
        resumed = _agy(*agy_capture.RESUMED_RUN)
        self.assertEqual(_read(fresh), (_OPENED_ALONE, _SINGLE, _AGY_FRESH_INPUTS))
        self.assertEqual(_read(resumed), (_OPENED_ALONE, _SINGLE, _AGY_RESUMED_INPUTS))
        samples = (*fresh.samples, *resumed.samples)
        self.assertEqual(len({sample[cases.CONVERSATION_ID] for sample in samples}), 1)

    def test_a_helper_generation_is_another_kind(self) -> None:
        collection = _agy(*agy_capture.GUIDE_RUN)
        self.assertEqual(_read(collection), (_GUIDE_CHANGES, _KIND_CHANGED, _GUIDE_INPUTS))

    def test_what_a_second_step_is_compared_as(self) -> None:
        for name, lines, expected in runs.SECOND_STEPS:
            with self.subTest(name):
                changes, change, _ = _read(_agy(*lines))
                self.assertEqual(changes, (runs.OPENED, expected))
                self.assertEqual(change, expected)

    def test_frames_naming_two_step_types(self) -> None:
        # The sample keeps the step type its first frame named, but neither is established for it, so it is compared
        # with no other step and the lead thread's summary names no kind for it.
        for name, lines in runs.TWO_KINDS:
            with self.subTest(name):
                collection = _agy(*lines)
                second = collection.samples[1]
                self.assertEqual(second[_SOURCE_KIND], "agent_response")
                changes = (second[_SAMPLE_CHANGE], collection.context[_SUMMARY_CHANGE])
                self.assertEqual(changes, (_KIND_UNESTABLISHED,) * 2)
                self.assertNotIn(_SOURCE_KIND, collection.context[_LAST])

    def test_a_subagent_conversation_is_a_branch(self) -> None:
        collection = _agy(*runs.SUBAGENT_STEPS)
        self.assertEqual(_read(collection), (_SUBAGENT_STEPS, runs.STEP_GROWN, _STEP_INPUTS))
        self.assertEqual(collection.status, coverage.COMPLETE)

    def test_a_step_naming_no_conversation(self) -> None:
        # It is the lead thread's only where the stream leaves no other conversation it could be.
        for name, lines, expected, kinds in runs.UNPLACED_STEPS:
            with self.subTest(name):
                unplaced = cases.Collected(request_agy.collect("\n".join(lines)).to_dict())
                self.assertEqual(_read(unplaced)[:2], expected)
                self.assertEqual(cases.column(unplaced.samples, "id_kind"), list(kinds))
