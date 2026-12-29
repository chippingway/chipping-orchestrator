# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trajectory parsing, request collection, Codex enrichment, and fail-open persistence.

One owner for the whole opt-in write: whether it happens at all, what the
stream is parsed into, the request usage collected beside it, what a Codex
run's missing capabilities are backfilled from, and the guard the entire block
rides. The request collection rides a guard of its own, so one that fails
costs neither record, and a Codex run is priced on its stdout alone.

How one collection serves a run's estimate, its `agent_exit` record, and its
trajectory, and what a refused stream leaves, is the trajectory sink section
behind `docs/observability.md#trajectory-sink-trajectory_log_path`.
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from orchestrator.observability.analytics import config as analytics_config, sink
from orchestrator.observability.analytics.trajectories import api, codex_sessions
from orchestrator.observability.analytics.trajectories.serialize import (
    build_trajectory_record,
)
from orchestrator.observability.usage import (
    metrics as usage_metrics,
    protocol,
    request_coverage as usage_request_coverage,
    trajectory as usage_trajectory,
    trajectory_models as usage_trajectory_models,
)

if TYPE_CHECKING:
    from orchestrator.observability.analytics.recording.models import (
        AgentExitContext,
        CodexCatalog,
    )


def codex_trajectory_changes(
    trajectory: usage_trajectory_models.AgentTrajectory,
    catalog: CodexCatalog,
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    if catalog.available_skills and not trajectory.skills.available:
        changes["skills"] = replace(
            trajectory.skills,
            available=tuple(catalog.available_skills),
        )
    if catalog.tools and not trajectory.tools:
        changes["tools"] = tuple(catalog.tools)
    return changes


def serializable(
    request_usage: usage_request_coverage.RequestUsage | None,
) -> usage_request_coverage.RequestUsage | None:
    """`request_usage`, once all of it is shown to serialize as the sink writes a record; raises where it does not."""
    if request_usage is not None:
        json.dumps(request_usage.to_dict(), sort_keys=True)
    return request_usage


def parsed_request_usage(
    context: AgentExitContext,
) -> usage_request_coverage.RequestUsage:
    """The run's request usage as its backend's collector reads it: a Codex run's from its native session log, open
    for the collection alone, and a resumed Claude run's in the session it resumed where its stream names none."""
    reading = codex_sessions.native_session(context) if context.backend == protocol.CODEX else nullcontext()
    with reading as native:
        return usage_trajectory.parse_agent_request_usage(
            context.backend,
            context.agent_result.stdout,
            context.fallback_model,
            native,
            context.resume_session_id,
        )


def collected_request_usage(
    context: AgentExitContext,
) -> usage_request_coverage.RequestUsage | None:
    """The run's one request usage collection, behind a failure boundary of its own: a Codex run's whatever the sinks,
    every other run's where the opt-in trajectory sink is on; None for those where it is off.

    A collector, lookup, or read whose exception reaches it, or a collection that would not serialize, logs and
    leaves a collection stating it failed.
    """
    trajectory_off = analytics_config.live_settings().trajectory_log_path is None
    if trajectory_off and context.backend != protocol.CODEX:
        return None
    try:
        return serializable(parsed_request_usage(context))
    except Exception:  # noqa: BLE001 - request usage is dropped, never the trajectory
        sink.log.exception(
            "issue=#%d analytics: request usage collection(%s) failed; trajectory record is unaffected",
            context.issue,
            context.backend,
        )
        return usage_request_coverage.RequestUsage.failed()


def agent_trajectory(
    context: AgentExitContext,
    catalog: CodexCatalog,
    request_usage: usage_request_coverage.RequestUsage | None,
    refused: bool = False,
) -> usage_trajectory_models.AgentTrajectory | None:
    """The trajectory one record is built from, None where there is nothing to record.

    `request_usage` is the run's one collection, None where none was made. A
    `refused` stream is one the run parsers would not read, so nothing is
    reconstructed from it -- the trajectory parse shares their decoder -- and
    the record holds the request usage its collector read past the refusal,
    or is not written at all where nothing was collected. A
    refused stream's record has no turn for a request to name, so the
    requests it keeps name none.
    """
    if refused:
        if request_usage is None:
            return None
        return usage_trajectory_models.AgentTrajectory(context.backend, request_usage=request_usage.unlinked())
    trajectory = usage_trajectory.parse_agent_trajectory(
        context.backend,
        context.agent_result.stdout,
    )
    changes: dict[str, Any] = {"request_usage": request_usage}
    if context.backend == protocol.CODEX:
        changes.update(codex_trajectory_changes(trajectory, catalog))
    return replace(trajectory, **changes)


def persist_trajectory_record(
    context: AgentExitContext,
    metrics: usage_metrics.UsageMetrics | None,
    codex_catalog: CodexCatalog,
    request_usage: usage_request_coverage.RequestUsage | None,
) -> None:
    """Build and append the denormalized trajectory record, where `agent_trajectory` has one to build."""
    from orchestrator.config import credentials

    trajectory = agent_trajectory(context, codex_catalog, request_usage, refused=metrics is None)
    if trajectory is None:
        return
    api.append_trajectory_record(
        build_trajectory_record(
            context,
            trajectory,
            metrics,
            credentials.redact_secrets,
        ),
    )


def maybe_record_trajectory(
    context: AgentExitContext,
    metrics: usage_metrics.UsageMetrics | None,
    codex_catalog: CodexCatalog,
    request_usage: usage_request_coverage.RequestUsage | None,
) -> None:
    """Parse, redact, truncate, and append one trajectory record -- gated on
    the opt-in `TRAJECTORY_LOG_PATH` and wrapped in its own fail-open guard.

    With the sink disabled (the default) neither the prompt nor the stream is
    read here. A parser bug, an unredactable payload, or a sink failure logs and is
    swallowed, so it never costs the baseline `agent_exit` record or the
    triggered skills `record_agent_exit` returns. `metrics` is None where the
    run parsers refused the stream (`agent_trajectory`).
    """
    if analytics_config.live_settings().trajectory_log_path is None:
        return
    try:
        persist_trajectory_record(context, metrics, codex_catalog, request_usage)
    except Exception:  # noqa: BLE001 - the trajectory is dropped, never the baseline record
        sink.log.exception(
            "issue=#%d analytics: trajectory record(%s) failed; baseline agent_exit record is unaffected",
            context.issue,
            context.backend,
        )
