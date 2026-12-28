# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The package API an agent run is driven through, over the agent-CLI
subprocess layer the package owns: dispatch to each backend, the environment a
run is spawned with, its result and option models, the reading of each CLI's
output, and the processes a run spawns and tears down. The initializer
publishes exactly four names (``__all__``), each its defining owner's own
object: the ``AgentResult`` and ``AgentRunOptions`` models, the ``run_agent``
dispatch entry, and the ``terminate_all_running`` shutdown hook.
"""
from __future__ import annotations

from orchestrator.agents import models as _agent_models, processes as _agent_processes, runner as _agent_runner

__all__ = (
    "AgentResult",
    "AgentRunOptions",
    "run_agent",
    "terminate_all_running",
)

terminate_all_running = _agent_processes.terminate_all_running
run_agent = _agent_runner.run_agent

AgentResult = _agent_models.AgentResult
AgentRunOptions = _agent_models.AgentRunOptions
