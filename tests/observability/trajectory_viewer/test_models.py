# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a record's immutable pieces are built through and read back as."""
from __future__ import annotations

import inspect
import unittest
from dataclasses import FrozenInstanceError

from orchestrator.observability.trajectory_viewer import models
from tests.observability.trajectory_viewer.trajectory_viewer_test_support import (
    AGY_TOKENS,
    ASSISTANT_MESSAGE,
    CLAUDE_TOKENS,
    CODEX_TOKENS,
    TOOL_BASH,
    TOOL_CALL,
    TOOL_RESULT,
)

_BODY_KEYWORD = "content"

_BODY = "ls -la"

_TOOL_ID = "t1"

_PROMPT = "prompt"

_OUTPUT = "output"

_INPUT_TOKENS = 12

_OUTPUT_TOKENS = 340

_CACHE_READ_TOKENS = 18240

_CACHE_WRITE_TOKENS = 512

_CACHED_TOKENS = 9


class ConstructionSignatureTest(unittest.TestCase):
    """An entry is built in a step's field order and reads its body back as `content`."""

    def test_an_entry_takes_its_fields_positionally(self) -> None:
        entry = models.TimelineEntry(TOOL_CALL, TOOL_BASH, _TOOL_ID, _BODY, 0)
        self.assertEqual(
            (entry.kind, entry.name, entry.tool_id, entry.content, entry.turn),
            (TOOL_CALL, TOOL_BASH, _TOOL_ID, _BODY, 0),
        )

    def test_a_body_is_read_back_as_content(self) -> None:
        # `content` is the key the sink writes and the attribute the page
        # reads; the field behind it is named apart so the dataclass can hold
        # both it and the property that answers with it. A bracket carries a
        # body and nothing else, so it names its body by keyword.
        entry = models.TimelineEntry(_PROMPT, entry_content=_BODY)
        self.assertEqual(
            (entry.kind, entry.content, entry.entry_content), (_PROMPT, _BODY, _BODY),
        )

    def test_an_omitted_field_takes_its_default(self) -> None:
        entry = models.TimelineEntry(TOOL_CALL)
        named = (entry.name, entry.tool_id, entry.content)
        self.assertEqual(named, ("", "", ""))
        self.assertIsNone(entry.turn)

    def test_reported_signature_is_field_order(self) -> None:
        # The read-only `content` answers for the body but is no constructor
        # keyword: the body is built under the field that holds it.
        self.assertEqual(
            tuple(inspect.signature(models.TimelineEntry).parameters),
            ("kind", "name", "tool_id", "entry_content", "turn"),
        )
        with self.assertRaises(TypeError):
            models.TimelineEntry(kind=TOOL_CALL, **{_BODY_KEYWORD: _BODY})


class ModelBehaviorTest(unittest.TestCase):
    """The pieces are frozen, and an entry answers what kind of thing it is."""

    def test_a_view_cannot_be_edited(self) -> None:
        # The page hands one object to a filter, a table, and a detail card,
        # so none of them can edit the record underneath the others.
        for view in (
            models.TimelineEntry(TOOL_CALL),
            models.TurnUsageView(),
            models.RunUsageView(),
        ):
            with self.subTest(view=type(view).__name__), self.assertRaises(FrozenInstanceError):
                view.turn = 1

    def test_an_entry_reports_a_call_and_the_output(self) -> None:
        # Only a tool call is a call, and only the closing bracket is the
        # output: a result, a message turn, and the prompt are neither.
        for kind, expected in (
            (TOOL_CALL, (True, False)),
            (TOOL_RESULT, (False, False)),
            (ASSISTANT_MESSAGE, (False, False)),
            (_PROMPT, (False, False)),
            (_OUTPUT, (False, True)),
        ):
            with self.subTest(kind=kind):
                entry = models.TimelineEntry(kind)
                self.assertEqual((entry.is_call, entry.is_output), expected)


class UsageTotalTest(unittest.TestCase):
    """Both usage summaries total each token once, or not at all."""

    def test_each_backend_counts_its_cache_once(self) -> None:
        # Claude's cache classes sit beside its input, so all four add up;
        # Codex's `cached_tokens` is part of its input, so adding it would
        # count those tokens twice.
        claude_counts = {
            "input_tokens": _INPUT_TOKENS,
            "output_tokens": _OUTPUT_TOKENS,
            "cache_read_tokens": _CACHE_READ_TOKENS,
            "cache_write_tokens": _CACHE_WRITE_TOKENS,
        }
        claude_total = sum(claude_counts.values())
        self.assertEqual(
            models.RunUsageView(
                **claude_counts, token_evidence=CLAUDE_TOKENS,
            ).total_tokens,
            claude_total,
        )
        self.assertEqual(
            models.TurnUsageView(
                **claude_counts, token_evidence=CLAUDE_TOKENS,
            ).total_tokens,
            claude_total,
        )
        codex = models.RunUsageView(
            input_tokens=_INPUT_TOKENS,
            output_tokens=_OUTPUT_TOKENS,
            cached_tokens=_CACHED_TOKENS,
            token_evidence=CODEX_TOKENS,
        )
        self.assertEqual(codex.total_tokens, _INPUT_TOKENS + _OUTPUT_TOKENS)

    def test_an_unstated_overlap_has_no_total(self) -> None:
        # A view built without evidence reads as a record that stated none:
        # with no cache count it still totals, and beside a nonzero one it has
        # no answer rather than a guess either way.
        self.assertEqual(models.RunUsageView().total_tokens, 0)
        self.assertEqual(models.TurnUsageView().total_tokens, 0)
        self.assertEqual(
            models.RunUsageView(
                input_tokens=_INPUT_TOKENS, output_tokens=_OUTPUT_TOKENS,
            ).total_tokens,
            _INPUT_TOKENS + _OUTPUT_TOKENS,
        )
        for cached in (
            models.RunUsageView(input_tokens=_INPUT_TOKENS, cached_tokens=_CACHED_TOKENS),
            models.TurnUsageView(
                input_tokens=_INPUT_TOKENS, cache_read_tokens=_CACHE_READ_TOKENS,
            ),
        ):
            with self.subTest(view=type(cached).__name__):
                self.assertIsNone(cached.total_tokens)
        self.assertIsNone(models.RunUsageView(
            input_tokens=_INPUT_TOKENS,
            cache_read_tokens=_CACHE_READ_TOKENS,
            token_evidence=AGY_TOKENS,
        ).total_tokens)
