# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent backend names, and the refusal of any other name."""
from __future__ import annotations

import unittest

from orchestrator.settings import agent_backends

# Spelled out rather than read off the owner: pinned state and analytics rows
# carry these names, so each is a current format a rename would break.
_PERSISTED_NAMES = ("claude", "codex", "agy")

_REFUSAL = "unknown agent backend 'gemini'; expected 'claude', 'codex', or 'agy'"


class AgentBackendNamesTest(unittest.TestCase):
    """The names keep their persisted spellings, in the order a choice offers them."""

    def test_names_are_the_persisted_spellings(self) -> None:
        self.assertEqual(agent_backends.AGENT_BACKENDS, _PERSISTED_NAMES)
        self.assertEqual(
            (agent_backends.CLAUDE, agent_backends.CODEX, agent_backends.AGY),
            _PERSISTED_NAMES,
        )

    def test_unknown_name_refusal_names_every_choice(self) -> None:
        # A `ValueError`, so every caller that catches the dispatchers' refusal
        # as one still does.
        refusal = agent_backends.UnknownAgentBackendError("gemini")
        self.assertIsInstance(refusal, ValueError)
        self.assertEqual(str(refusal), _REFUSAL)


if __name__ == "__main__":
    unittest.main()
