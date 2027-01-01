# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The package API one finished agent run is metered through: the parsers of
the provider payloads a run is metered from -- token and cost metering, skill
evidence, and the ordered timeline with its per-request usage -- over a shared
JSONL vocabulary and the first-party price catalogue, beside how a cost reads
in words with its basis and completeness. The initializer
publishes exactly the nine parsers and the six result types their answers are
built from (``__all__``), each bound once at import to its defining owner's
own object. No owner here reads a file or reaches the workflow that calls it.
"""
from orchestrator.observability.usage import (
    metrics as _metrics,
    skills as _skills,
    trajectory as _trajectory,
    trajectory_models as _records,
)

__all__ = (
    "AgentTrajectory",
    "SkillTriggers",
    "SourceItem",
    "TrajectoryStep",
    "TurnUsage",
    "UsageMetrics",
    "parse_agent_skills",
    "parse_agent_trajectory",
    "parse_agent_usage",
    "parse_claude_skills",
    "parse_claude_trajectory",
    "parse_claude_usage",
    "parse_codex_skills",
    "parse_codex_trajectory",
    "parse_codex_usage",
)

UsageMetrics = _metrics.UsageMetrics
parse_agent_usage = _metrics.parse_agent_usage
parse_claude_usage = _metrics.parse_claude_usage
parse_codex_usage = _metrics.parse_codex_usage

SkillTriggers = _skills.SkillTriggers
parse_agent_skills = _skills.parse_agent_skills
parse_claude_skills = _skills.parse_claude_skills
parse_codex_skills = _skills.parse_codex_skills

AgentTrajectory = _records.AgentTrajectory
SourceItem = _records.SourceItem
TrajectoryStep = _records.TrajectoryStep
TurnUsage = _records.TurnUsage
parse_agent_trajectory = _trajectory.parse_agent_trajectory
parse_claude_trajectory = _trajectory.parse_claude_trajectory
parse_codex_trajectory = _trajectory.parse_codex_trajectory
