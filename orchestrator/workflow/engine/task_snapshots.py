# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hand a developer return to its workflow and the attachments it supplied, by kind, to the observation recorders.

The reply is framed once. A completed, identified run's snapshot lines go to
`recorder`, and its scores to `assessment_recording` beside the change request
its prompt delivered -- even with no line, so missing scores are diagnosed.
"""
from __future__ import annotations

from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.observability.analytics.observations import (
    assessment_recording,
    attachments,
    recorder,
    records,
)
from orchestrator.workflow.engine import completion_records, report_minting, report_outcomes
from orchestrator.workflow.engine.prompt_inputs import DeveloperPrompt


def receive(
    returned: AgentResult, stage: str, handoff: completion_records.CompletionHandoff | None, prompt: DeveloperPrompt,
    state: PinnedState,
) -> report_outcomes.DeveloperResult:
    """Frame the reply once, recording only from an identified, completed run, each kind its recorder reads.

    `prompt` is what the attempt was handed: its requirements and any change request it delivered.
    """
    public, attachment = report_outcomes.public_run(returned)
    if attachment is None or public.invocation is None:
        return public
    if public.unfinished_steps or public.terminal_failure is not None:
        return public
    assessed = prompt.findings is not None or bool(attachment.read_by(attachments.FINDING_ASSESSMENTS))
    if not (assessed or attachment.read_by(attachments.TASK_SNAPSHOT)):
        return public
    run = _observed(public, stage, handoff, prompt, state)
    path = recorder.sink_path()
    if attachment.read_by(attachments.TASK_SNAPSHOT):
        recorder.record_task_snapshot(run, attachment, path)
    if assessed:
        assessment_recording.record_assessments(run, prompt.findings, attachment, path)
    return public


def _observed(
    public: report_outcomes.DeveloperResult,
    stage: str,
    handoff: completion_records.CompletionHandoff | None,
    prompt: DeveloperPrompt,
    state: PinnedState,
) -> records.ObservedRun:
    """The run `public` came back from, as its observations name it, on the road `handoff` froze or else `stage`."""
    revision = handoff.requirements_revision if handoff else None
    return records.ObservedRun(
        invocation=public.invocation, stage=stage, route=handoff.route.value if handoff else stage,
        requirements_revision=prompt.requirements_revision,
        report_requirements=report_minting.report_requirements(state, revision) or None,
        report_outcome=public.outcome_name,
    )
