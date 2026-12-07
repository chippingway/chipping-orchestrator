# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hand a developer return to its workflow and any supplied attachment to the observation recorder."""
from __future__ import annotations

from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.observability.analytics.observations import recorder, records
from orchestrator.workflow.engine import completion_records, report_minting, report_outcomes


def receive(
    returned: AgentResult, stage: str, handoff: completion_records.CompletionHandoff | None, requirements: str | None,
    state: PinnedState,
) -> report_outcomes.DeveloperResult:
    """Frame the reply once, recording only supplied lines from an identified, completed run."""
    public, attachment = report_outcomes.public_run(returned)
    if attachment is None or not attachment.lines or public.invocation is None:
        return public
    if public.unfinished_steps or public.terminal_failure is not None:
        return public
    revision = handoff.requirements_revision if handoff else None
    run = records.ObservedRun(
        invocation=public.invocation, stage=stage, route=handoff.route.value if handoff else stage,
        requirements_revision=requirements,
        report_requirements=report_minting.report_requirements(state, revision) or None,
        report_outcome=public.outcome_name,
    )
    recorder.record_task_snapshot(run, attachment, recorder.sink_path())
    return public
