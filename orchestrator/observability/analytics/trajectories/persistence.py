# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Trajectory parsing, request collection, Codex enrichment, and fail-open persistence.

One owner for the whole opt-in write: whether it happens at all, what the
stream is parsed into, the request usage collected beside it, what a Codex
run's missing capabilities are backfilled from, and the guard the entire block
rides. They sit together because they are one decision -- the sink being off
is what makes the parse never run, and the parse failing is what the guard
exists to swallow. The request collection rides a guard of its own, so a
collector that fails costs the trajectory and the run's accounting nothing; a
Codex run's native session log is looked up and read inside that same guard
(`codex_sessions`). A Codex run's requests are collected whatever the sink,
since its estimate prices each request its native log sizes and one run has
one cost; every other run's only while the sink is on. The collection runs
once per exit, before either record is written and before the usage parse
(`collected_request_usage`): the estimate reads it, the baseline `agent_exit`
record carries the compaction count read off it whole while the sink is on,
and the trajectory the same collection, truncated to its budget only when it
is serialized. A stream the run parsers refused is parsed
into nothing -- the trajectory parse shares their decoder -- yet its request
usage, which the collector reads past the refusal, is still written, on a
record marked as refused and carrying no run usage.

The gate reads the opt-in knob off the `settings` holder inside the call, and
the append it ends with is the `api` owner's own -- the sink is never reached
back through the recorders that composed this write. The redactor is named
inside the call, so the append path costs the credential owner nothing until
the sink an operator turned on has something to write.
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

    Collected once, before the usage parse and either record, so the Codex
    estimate, the baseline `agent_exit` record's compaction count, and the
    trajectory record's `request_usage` are read off the same collection --
    the count off all of it, ahead of the budget the trajectory draws its
    markers under -- and a Codex run's cost is the same whether or not the
    sink is on. With the sink off nothing but a Codex run's native session
    log is looked up or read, and the baseline record carries no count.

    The collector reads the run's stdout whether or not the CLI returned a
    session id, a failed or interrupted run's included, since what it printed
    is attributable to this invocation either way; a Codex run's requests are
    in its native session log instead, which is looked up by the session id
    the run returned and the launch observed for it, and read inside the
    boundary. The boundary covers the field's serialization too, which is
    checked here the way the sink writes a record. A collector, lookup, or
    read that raises, or a collection that would not serialize, logs and
    leaves a collection stating it failed, so the trajectory beside it is
    written exactly as it would have been, the Codex estimate prices the run's
    stdout record on its own, the baseline `agent_exit` record states its
    compaction count unavailable while the sink is on and nothing else
    differently, and the workflow behind that is untouched.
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
    record with no timeline has no turn for a request to name, so the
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
    """Build and append the denormalized trajectory record.

    `metrics` is None where the run parsers refused the stream: the record
    then carries the request usage alone, and none is written where there is
    none to carry. `request_usage` is the collection `collected_request_usage`
    made for this exit, never collected again here.

    The redactor is reached inside the write rather than bound at import: it
    is the one thing this owner needs from outside the observability tree, and
    naming it here keeps a producer that imports the recording path from
    paying for the credential owner behind a sink that is off by default.
    """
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

    A no-op when the trajectory sink is disabled (the default), so the
    orchestrator-built prompt (`user_input`) -- and the parse/redact work
    itself -- happens ONLY when an operator turned the sink on. `metrics` is
    the `UsageMetrics` `record_agent_exit` already parsed for the baseline
    `agent_exit` record; it is threaded through (never re-parsed) so the
    trajectory record can carry a denormalized `run_usage` summary. The whole
    block rides a dedicated try/except: a parser bug, an unredactable
    payload, or a sink IO failure logs and is swallowed so it can never drop
    the baseline `agent_exit` usage / cost record or the `skill_triggered`
    audit events, all of which were already produced before this runs.

    `metrics` is None where `record_agent_exit` found the stream refused by
    the run parsers and wrote no baseline record: no total is published, and
    the trajectory record, where one is written, carries the run's request
    usage alone, since the request collector reads past what the run parsers
    refuse.

    `codex_catalog` carries the out-of-band offered-skills and offered-tools
    sets `record_agent_exit` discovered for a codex run (empty for claude,
    whose offered sets already ride its stream). When present they backfill
    the codex trajectory's otherwise-empty
    `skills.available` / `tools` so the trajectory viewer's "Skills available"
    and "Tools offered" chips match a claude run's; a non-empty stream-parsed
    set is never overridden.

    `request_usage` is the run's one collection, made by
    `collected_request_usage` before the baseline record was written; it rides
    the record as collected, its markers and samples drawn under the record
    budget only here.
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
