# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The package API one finished agent run is metered through.

Home of the provider payloads a run is metered from. The owners divide by what
a payload has to be turned into: the JSONL vocabulary and the resilient line
decoder every provider reads through (``protocol``, ``event_stream``); the
cost basis, completeness, and reduction, the reasons an estimate leaves usage
unpriced, and the token-counter semantics, every cost surface records and
reads back alike (``cost_evidence``, ``unpriced``, ``token_evidence``); the
price catalogue, its dated rows and bounded model lookup, and the nested
model-name lookup an estimate needs (``prices``, ``price_catalogue``,
``model_names``); the per-provider frame decoding, settlement, request
scoping, and run summary the token counts and estimates come from
(``claude_rows``, ``claude_requests``, ``claude_settlement``,
``claude_summary``, ``codex_rows``, ``codex_requests``, ``codex_summary``,
``agy_events``, ``agy_requests``, ``agy_summary``); the shell scanning and
command classification a codex skill reference is inferred from (``shell_segments``, ``skill_commands``,
``skills_claude``, ``skills_codex``); the records and per-provider
reconstruction one timeline is rebuilt into (``trajectory_models``,
``trajectory_claude_blocks``, ``trajectory_claude_stream``,
``trajectory_claude_turns``, ``trajectory_codex``,
``trajectory_codex_items``, ``trajectory_codex_payloads``, ``trajectory_agy``);
and the per-request usage a run's stream is collected into -- its records,
common normalization, coverage, context changes, and bounded scan, the Antigravity collector
with its step fold and conversation attribution, the Claude collector with
its stream fold, request fold, counter reading, and process reports, and the
Codex collector over the native session log lines it is handed, with the
scope proving which of them one invocation wrote and the turns they open and
settle usage in, its log fold, the branch history the fold moves and the
settlement reads, the markers and subagent threads the lines name, report
settlement, and counter reading, and the
compaction count an `agent_exit` record reads off a collection (``request_models``,
``request_normalization``, ``request_coverage``, ``request_compactions``, ``request_context``,
``request_scan``,
``request_agy``, ``request_agy_steps``, ``request_agy_branches``,
``request_claude``, ``request_claude_stream``, ``request_claude_messages``,
``request_claude_counters``, ``request_claude_reports``, ``request_codex``,
``request_codex_scope``, ``request_codex_turns``, ``request_codex_fold``,
``request_codex_history``, ``request_codex_notes``,
``request_codex_settlement``, ``request_codex_counters``). The request collectors are dispatched beside
the trajectory parsers on ``trajectory``, the Codex one reading only the lines
the trajectory sink's native reader hands it. None of them is published here,
and none reads a file.

This initializer re-exports the narrow public surface (``__all__``): the nine
parsers a caller dispatches through -- dispatch plus the Codex and Claude
parsers for token and cost (``metrics``), skill evidence (``skills``), and the ordered timeline
(``trajectory``) -- plus the six result types they hand back: ``UsageMetrics``
and ``SkillTriggers`` beside the parsers that fill them, and the
``AgentTrajectory`` / ``TrajectoryStep`` / ``SourceItem`` / ``TurnUsage``
quartet on ``trajectory_models``. Each is bound here once, at import, to the
owner's own object rather than a wrapper around it; that binding does not
follow a later patch, so a test intercepting a parser targets the module its
caller imported. Everything else -- the cost and token evidence, the unpriced
reasons, the price catalogue, the protocol keys, the per-provider decoders --
is reached on its owner, so nothing private is published here.

The parser is what a tracked run counts its per-issue usage from, so no owner
here may reach the workflow that calls it: the dependency runs the other way,
and a parser is fed a payload rather than an issue.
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
