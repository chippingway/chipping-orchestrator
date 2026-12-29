# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trajectory usage, turn, item-accounting, step, and record serialization.

One owner for the shape an `agent_trajectory` record has: which run metadata
rides along, which free-text fields are sanitized on the way in, and the order
the variable arrays are charged to the record budget in. What each field holds
is the trajectory sink section behind
`docs/observability.md#trajectory-sink-trajectory_log_path`.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

from orchestrator.observability.analytics import invocation_identity, sink
from orchestrator.observability.analytics.trajectories import models, requests, sanitize
from orchestrator.observability.usage import (
    metrics as usage_metrics,
    trajectory_models as usage_trajectory_models,
)

if TYPE_CHECKING:
    from orchestrator.observability.analytics.recording.models import AgentExitContext

# The dispositions a parser assigns, each counted at zero too, so one run's
# counts are comparable to another's.
ITEM_DISPOSITIONS = (
    usage_trajectory_models.ITEM_STORED,
    usage_trajectory_models.ITEM_UNSUPPORTED,
    usage_trajectory_models.ITEM_EXCLUDED,
    usage_trajectory_models.ITEM_EMPTY,
)

IDENTIFIED_ITEMS = "identified"


def trajectory_usage(metrics: usage_metrics.UsageMetrics | None) -> dict[str, Any] | None:
    """The run's usage summary, None where `metrics` is None."""
    if metrics is None:
        return None
    run_usage = metrics.to_dict()
    run_usage.pop("backend", None)
    return run_usage


def item_counts(
    source_items: tuple[usage_trajectory_models.SourceItem, ...],
) -> dict[str, int]:
    """Total one run's identified items by the disposition each got.

    Fixed-shape and fixed-size: how many items the stream identified, then one
    count per disposition whether or not the run produced any of it. A run whose
    stream identified nothing is counted as nothing rather than as zeros, so the
    record leaves the field off.
    """
    if not source_items:
        return {}
    counted = Counter(source_item.disposition for source_item in source_items)
    counts = {IDENTIFIED_ITEMS: len(source_items)}
    for disposition in ITEM_DISPOSITIONS:
        counts[disposition] = counted[disposition]
    return counts


def trajectory_headline(
    context: AgentExitContext,
    trajectory: usage_trajectory_models.AgentTrajectory,
    metrics: usage_metrics.UsageMetrics | None,
    redact: sanitize.Redactor,
    limits: models.TrajectoryLimits,
) -> models.TrajectoryHeadline:
    return models.TrajectoryHeadline(
        user_input=sanitize.redact_and_truncate(context.prompt, redact, limits),
        system_prompt=sanitize.redact_and_truncate(
            trajectory.system_prompt, redact, limits,
        ),
        output=sanitize.redact_and_truncate(
            trajectory.final_output, redact, limits,
        ),
        run_usage=trajectory_usage(metrics),
        source_item_counts=item_counts(trajectory.source_items),
        request_summary=requests.request_summary(trajectory.request_usage, redact),
    )


def trajectory_step(
    step: usage_trajectory_models.TrajectoryStep,
    redact: sanitize.Redactor,
    limits: models.TrajectoryLimits,
) -> dict[str, Any]:
    step_dict: dict[str, Any] = {
        "kind": step.kind,
        "name": step.name or None,
        "tool_id": step.tool_id or None,
        "content": sanitize.redact_and_truncate(step.content, redact, limits),
    }
    if step.turn is not None:
        step_dict["turn"] = step.turn
    return step_dict


def bounded_trajectory_steps(
    trajectory: usage_trajectory_models.AgentTrajectory,
    budget: models.TrajectoryBudget,
    redact: sanitize.Redactor,
    limits: models.TrajectoryLimits,
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    if budget.truncated:
        return steps
    for step in trajectory.steps:
        step_dict = trajectory_step(step, redact, limits)
        if not budget.include(step_dict):
            break
        steps.append(step_dict)
    return steps


def bounded_arrays(
    trajectory: usage_trajectory_models.AgentTrajectory,
    budget: models.TrajectoryBudget,
    redact: sanitize.Redactor,
    limits: models.TrajectoryLimits,
) -> models.TrajectoryArrays:
    """Draw one record's variable arrays in the order they are charged.

    The order is the contract. The per-turn usage, the source item
    accounting, and the request usage markers and samples are small rows of no
    free text that a reader needs whole runs of, so they are drawn first,
    in that order; the steps -- the one array whose entries carry redacted
    free text -- are drawn from what is left.
    """
    turns = budget.bounded(trajectory.turns)
    source_items = budget.bounded(trajectory.source_items)
    request_usage = requests.bounded_request_usage(trajectory.request_usage, budget, redact)
    return models.TrajectoryArrays(
        turns=turns,
        source_items=source_items,
        request_usage=request_usage,
        steps=bounded_trajectory_steps(trajectory, budget, redact, limits),
        source_items_truncated=len(source_items) < len(trajectory.source_items),
    )


def build_trajectory_record(
    context: AgentExitContext,
    trajectory: usage_trajectory_models.AgentTrajectory,
    metrics: usage_metrics.UsageMetrics | None,
    redact: sanitize.Redactor,
) -> dict:
    """Assemble one `agent_trajectory` record, its free text redacted and truncated.

    Where `metrics` is None, the record writes no
    `run_usage` and is marked `stream_refused`.

    `run_usage` skips redaction, as the turns, the source items, and the tool,
    skill, and step names do: each is treated as metadata, its model names
    included, and their contents are not validated.
    """
    limits = models.current_limits()
    headline = trajectory_headline(context, trajectory, metrics, redact, limits)
    budget = models.TrajectoryBudget(
        headline.serialized_size,
        limits.record_budget,
    )
    arrays = bounded_arrays(trajectory, budget, redact, limits)
    return sink.build_record(
        repo=context.repo,
        issue=context.issue,
        event="agent_trajectory",
        stage=context.stage,
        agent_role=context.agent_role,
        backend=context.backend,
        session_id=context.agent_result.session_id,
        invocation=invocation_identity.invocation_fields(context.agent_result.invocation),
        review_round=context.review_round,
        retry_count=context.retry_count,
        user_input=headline.user_input,
        system_prompt=headline.system_prompt,
        tools=list(trajectory.tools) or None,
        skills_triggered=list(trajectory.skills.triggered) or None,
        skills_available=list(trajectory.skills.available) or None,
        run_usage=headline.run_usage,
        source_item_counts=headline.source_item_counts or None,
        turns=arrays.turns or None,
        source_items=arrays.source_items or None,
        source_items_truncated=arrays.source_items_truncated or None,
        request_usage=arrays.request_usage,
        steps=arrays.steps,
        output=headline.output,
        truncated=budget.truncated or None,
        stream_refused=True if metrics is None else None,
    )
