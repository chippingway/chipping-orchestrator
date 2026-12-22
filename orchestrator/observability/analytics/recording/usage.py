# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Usage parsing for one completed tracked agent run.

The token and cost half of an `agent_exit`: what the provider's stdout is
metered into, beside the run's request usage collection a Codex estimate
prices each request it sizes from, and the one boundary where a stream the
parser cannot read cancels the record instead of degrading it. The parsed
metrics are also attached back onto the result the caller still holds, which
is what lets the per-issue accounting count the same object the record was
built from. The record itself stays observational: the meter is the pinned
comment's.
"""

from __future__ import annotations

from orchestrator.observability.analytics import sink
from orchestrator.observability.analytics.recording.models import AgentExitContext
from orchestrator.observability.usage import (
    metrics as usage_metrics,
    price_catalogue,
    request_coverage as usage_request_coverage,
)


def parse_agent_exit_usage(
    context: AgentExitContext,
    request_usage: usage_request_coverage.RequestUsage | None,
    span: price_catalogue.UsageSpan,
) -> usage_metrics.UsageMetrics | None:
    """Parse usage and attach it to the result, failing open on bad streams.

    `request_usage` is the run's one request usage collection, None where none was made, and `span` the `duration_s`
    seconds the run spent its usage over, ending as its exit began to be recorded.
    """
    try:
        metrics = usage_metrics.parse_agent_usage(
            context.backend,
            context.agent_result.stdout,
            fallback_model=context.fallback_model,
            span=span,
            requests=request_usage,
        )
    except Exception:  # noqa: BLE001 - an unreadable stream cancels the record, not the tick
        sink.log.exception(
            "issue=#%d analytics: parse_agent_usage(%s) failed; skipping record",
            context.issue,
            context.backend,
        )
        return None
    context.agent_result.usage = metrics
    return metrics
