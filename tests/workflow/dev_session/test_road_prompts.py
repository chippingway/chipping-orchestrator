# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What each completion road adds to the prompt it hands an attempt.

The two implementing roads end theirs on the task snapshot request. Any other
road hands its prompt on as it was built, except that a prompt delivering a
reviewer's change request ends, on every road, on the request to score its
items.
"""
from __future__ import annotations

import unittest

from orchestrator.observability.analytics.observations import assessments
from orchestrator.workflow.engine import completion_routes as _routes, prompt_inputs, prompt_notes
from tests.workflow.dev_session import held_capture_test_support as _held

_NOTE = prompt_notes._TASK_SNAPSHOT_NOTE

_PROMPT = "Implement the issue."

_ASKING = frozenset((_routes.CompletionRoute.IMPLEMENTATION, _routes.CompletionRoute.RESUME))


class RoadPromptTest(unittest.TestCase):
    """What a road asks of the agent, over every road there is."""

    def test_only_the_implementing_roads_ask(self) -> None:
        prompt = prompt_inputs.DeveloperPrompt(_PROMPT, "abc")
        for route in _routes.CompletionRoute:
            with self.subTest(route=route):
                asked = _held.road(_held.ISSUE, route).asked(prompt)
                expected = f"{_PROMPT}\n\n{_NOTE}" if route in _ASKING else _PROMPT
                self.assertEqual((asked.text, asked.requirements_revision), (expected, "abc"))

    def test_every_road_asks_for_delivered_scores(self) -> None:
        delivered = assessments.DeliveredFindings("review", 2)
        prompt = prompt_inputs.DeveloperPrompt(_PROMPT, "abc", delivered)
        note = prompt_notes._finding_assessments_note(delivered.count)
        self.assertIn("items 1 to 2, and only those", note)
        self.assertIn(f"here:\n\n  {assessments.TEMPLATE}\n\n", note)
        for route in _routes.CompletionRoute:
            with self.subTest(route=route):
                asked = _held.road(_held.ISSUE, route).asked(prompt)
                self.assertEqual(asked.findings, delivered)
                self.assertEqual(asked.text.count(note), 1)
                self.assertTrue(asked.text.endswith(note))
