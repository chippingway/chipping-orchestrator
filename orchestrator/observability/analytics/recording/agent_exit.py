# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The `agent_exit` flow: what one finished run is summarized into.

The order here is the contract. The span the run spent its usage over is
taken first, so the collection's own time costs no estimate its dated rates.
The request usage is collected next, once, because the usage parse, the
baseline record's compaction count, and the trajectory all read that one
collection. Usage is parsed next, because a stream it cannot read
cancels the baseline record, the Codex catalog next because the skill fields
fall back to it, and the write last -- the allowlisted baseline event, then the opt-in
trajectory beside it under its own guard. What the baseline record carries is
the `agent_exit` records section behind
`docs/observability.md#analytics-sink-analytics_log_path`.

The producer-facing recorder is here rather than beside its four siblings on
``events`` because this is the only family with a sequence to own.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from orchestrator.observability.analytics import config as analytics_config, invocation_identity
from orchestrator.observability.analytics.recording import events
from orchestrator.observability.analytics.recording.catalog import discover_codex_catalog
from orchestrator.observability.analytics.recording.models import (
    AgentExitContext,
    AgentExitSkillFields,
    CodexCatalog,
)
from orchestrator.observability.analytics.recording.skills import parse_agent_exit_skills
from orchestrator.observability.analytics.recording.usage import parse_agent_exit_usage
from orchestrator.observability.analytics.trajectories import (
    persistence as trajectory_persistence,
)
from orchestrator.observability.usage import (
    cost_evidence as usage_cost,
    metrics as usage_metrics,
    price_catalogue,
    request_compactions,
    request_coverage as usage_request_coverage,
    token_evidence as usage_tokens,
    unpriced as usage_unpriced,
)


def observed_compactions(
    context: AgentExitContext,
    request_usage: usage_request_coverage.RequestUsage | None,
) -> dict[str, Any]:
    """The compaction count and coverage fields the baseline record carries, read off the run's one collection.

    Empty where no collection was made or the trajectory sink is off, so the record states no count; a count that
    cannot be read off the collection or turned into its fields logs and is empty the same way, never costing the
    record.
    """
    if request_usage is None or analytics_config.live_settings().trajectory_log_path is None:
        return {}
    try:
        return request_compactions.CompactionCount.of(request_usage).to_dict()
    except Exception:  # noqa: BLE001 - the count is left off, never the baseline record
        events.log.exception(
            "issue=#%d analytics: compaction count(%s) failed; agent_exit record carries none",
            context.issue,
            context.backend,
        )
        return {}


def build_agent_exit_record(
    context: AgentExitContext,
    metrics: usage_metrics.UsageMetrics,
    skill_fields: AgentExitSkillFields,
    compaction_fields: dict[str, Any] | None = None,
) -> dict:
    """Build the allowlisted baseline event without raw run content.

    Metrics holding no evidence leave both evidence keys off, `unpriced_reasons` is written only on a run they
    explain, and `invocation` is left off a result no tracked spawn
    stamped one on. `compaction_fields` are the `compaction_count` and `compaction_coverage` the run's request usage
    collection established (`observed_compactions`); None or empty leaves both keys off.
    """
    usage_fields = metrics.to_dict()
    return events.build_record(
        repo=context.repo,
        issue=context.issue,
        event="agent_exit",
        stage=context.stage,
        agent_role=context.agent_role,
        backend=context.backend,
        agent_spec=context.agent_spec,
        resume_session_id=context.resume_session_id,
        session_id=context.agent_result.session_id,
        invocation=invocation_identity.invocation_fields(context.agent_result.invocation),
        review_round=context.review_round,
        retry_count=context.retry_count,
        duration_s=context.duration_s,
        exit_code=context.agent_result.exit_code,
        timed_out=context.agent_result.timed_out,
        input_tokens=metrics.input_tokens,
        output_tokens=metrics.output_tokens,
        cached_tokens=metrics.cached_tokens,
        cache_read_tokens=metrics.cache_read_tokens,
        cache_write_tokens=metrics.cache_write_tokens,
        models=list(metrics.models),
        turns=metrics.turns,
        cost_usd=metrics.cost_usd,
        cost_source=metrics.cost_source,
        cost_evidence=usage_fields[usage_cost.COST_EVIDENCE],
        token_evidence=usage_fields[usage_tokens.TOKEN_EVIDENCE],
        unpriced_reasons=usage_fields.get(usage_unpriced.UNPRICED_REASONS),
        skills_triggered=skill_fields.skills_triggered,
        skills_triggered_count=skill_fields.skills_triggered_count,
        skills_available=skill_fields.skills_available,
        skill_levels=skill_fields.skill_levels,
        skills_evidence=skill_fields.skills_evidence,
        skills_incidental=skill_fields.skills_incidental,
        skills_incidental_count=skill_fields.skills_incidental_count,
        **(compaction_fields or {}),
    )


def persist_agent_exit(
    context: AgentExitContext,
    metrics: usage_metrics.UsageMetrics,
    skill_fields: AgentExitSkillFields,
    codex_catalog: CodexCatalog,
    request_usage: usage_request_coverage.RequestUsage | None,
) -> None:
    """Write the baseline event, then the trajectory under a guard of its own."""
    events.append_record(
        build_agent_exit_record(context, metrics, skill_fields, observed_compactions(context, request_usage)),
    )
    trajectory_persistence.maybe_record_trajectory(
        context,
        metrics,
        codex_catalog,
        request_usage,
    )


def collected_usage(
    context: AgentExitContext,
) -> tuple[usage_request_coverage.RequestUsage | None, usage_metrics.UsageMetrics | None]:
    """The run's one request usage collection, and its usage parsed beside it; None for a stream the parser refused."""
    span = price_catalogue.UsageSpan.ending_now(context.duration_s)
    request_usage = trajectory_persistence.collected_request_usage(context)
    return request_usage, parse_agent_exit_usage(context, request_usage, span)


def record_agent_exit(context: AgentExitContext) -> list[str] | None:
    """Collect, parse, persist, and return triggered skills for one completed run.

    A failed usage parse writes no baseline record, reads no skills, and returns None.
    Every step reads the context with its issue number coerced to `int`.
    """
    context = dataclasses.replace(context, issue=int(context.issue))
    request_usage, metrics = collected_usage(context)
    if metrics is None:
        trajectory_persistence.maybe_record_trajectory(context, None, CodexCatalog(), request_usage)
        return None
    codex_catalog = discover_codex_catalog(context)
    skill_fields = parse_agent_exit_skills(context, codex_catalog)
    persist_agent_exit(context, metrics, skill_fields, codex_catalog, request_usage)
    return skill_fields.skills_triggered
