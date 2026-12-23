# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Runtime annotation and public-surface checks for the agents package."""

from __future__ import annotations

import typing
import unittest

from orchestrator import agents as _agents
from orchestrator.agents import (
    agy_failures as _agent_agy_failures,
    models as _agent_models,
    processes as _agent_processes,
    provider_failures as _agent_provider_failures,
    runner as _agent_runner,
)
from orchestrator.agents.backends import agy as _agent_agy, claude as _agent_claude, codex as _agent_codex

# Agent-package functions annotated against the `models` owner -- the runner,
# provider-failure, and AGY failure owners plus the backends. Their hints
# must resolve at runtime, so the owner stays importable at module scope rather
# than only for static type checkers.
_OWNER_ANNOTATED_FUNCS = (
    _agent_agy.agy_command,
    _agent_agy.agy_result,
    _agent_agy.run_agy,
    _agent_codex.codex_command,
    _agent_codex.run_codex,
    _agent_claude.claude_command,
    _agent_claude.claude_process_last_message,
    _agent_claude.run_claude,
    _agent_runner.run_agent,
    _agent_runner.build_agent_result,
    _agent_runner.log_agent_spawn,
    _agent_provider_failures.is_transient_provider_failure,
    _agent_provider_failures.is_provider_refusal,
    _agent_provider_failures.codex_usage_limit_failure,
    _agent_provider_failures.codex_cyber_policy_failure,
    _agent_agy_failures.terminal_failure,
)


class RuntimeAnnotationTest(unittest.TestCase):
    """Owner-typed annotations stay runtime-resolvable across the package.

    The runner owner and the Codex / Claude backends annotate against the
    `models` owner, and `typing.get_type_hints()` -- exercised by tooling and
    introspection -- evaluates those annotations in each function's globals.
    The owner names must therefore be bound at runtime, not only for static
    type checkers.
    """

    def test_leaf_function_hints_resolve(self) -> None:
        for owner_annotated in _OWNER_ANNOTATED_FUNCS:
            with self.subTest(function=owner_annotated.__qualname__):
                # An unbound owner name surfaces here as NameError.
                typing.get_type_hints(owner_annotated)


class PublicSurfaceTest(unittest.TestCase):
    """The facade publishes a narrow `__all__` backed by owner identities."""

    def test_all_names_the_narrow_public_surface(self) -> None:
        self.assertEqual(
            _agents.__all__,
            (
                "AgentResult",
                "AgentRunOptions",
                "run_agent",
                "terminate_all_running",
            ),
        )

    def test_public_names_are_owner_re_exports(self) -> None:
        # Each public name resolves to the owning module's object rather than a
        # copy, so a caller reaching through the facade sees the owner's
        # definition and a monkeypatch on it stays observable.
        self.assertIs(_agents.run_agent, _agent_runner.run_agent)
        self.assertIs(_agents.AgentResult, _agent_models.AgentResult)
        self.assertIs(_agents.AgentRunOptions, _agent_models.AgentRunOptions)
        self.assertIs(
            _agents.terminate_all_running,
            _agent_processes.terminate_all_running,
        )

    def test_facade_hides_owner_only_names(self) -> None:
        # The facade's surface is `__all__` alone. Backend dispatch entries,
        # the credential / session / backend-command helpers, the
        # transient-provider verdict, and the process-group operations under
        # the one published shutdown hook belong to their owner modules, so
        # reaching one through the facade must fail loudly rather than resolve.
        for owner_only_name in (
            "_run_codex",
            "_run_claude",
            "_filter_agent_env",
            "_agent_env",
            "parse_session_id",
            "is_transient_provider_failure",
            "_claude_last_message",
            "_claude_command",
            "_codex_command",
            "CodexResult",
            "AgentRunOptionFields",
            "communicate_bounded",
            "terminate_process_group",
        ):
            with self.subTest(name=owner_only_name), self.assertRaises(AttributeError):
                getattr(_agents, owner_only_name)
