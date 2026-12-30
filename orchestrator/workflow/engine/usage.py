# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Invoke an agent only after its lifetime run charge is durable.

What the charge is, what the run's usage is accounted under, and what holds
where either did not land are in `docs/state-machine.md#pinned-state` ("The
agent-run circuit" and "Pinned state"). What the exit records is in
`docs/observability.md#analytics-sink-analytics_log_path`."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from orchestrator.agents import runner as _agent_runner
from orchestrator.agents.models import AgentResult
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import (
    invocations as _invocations,
    run_charge_state as _run_charge_state,
    run_circuit as _run_circuit,
    run_reporting as _run_reporting,
    run_requests as _run_requests,
    usage_checkpoint as _usage_checkpoint,
)

log = logging.getLogger("orchestrator.workflow")


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _run_agent_tracked(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    request: _run_requests._AgentRunRequest | None = None,
    **request_fields: Any,
) -> AgentResult:
    """Run an agent, bookending the spawn with `agent_spawn` / `agent_exit`
    audit events and handing its exit to the analytics recorder.

    The `budget` names the issue the charge is written on, and it is
    also where the issue number every audit and analytics field below is
    stamped with comes from, so the charge and the record cannot name
    different issues.

    A launch the circuit refuses returns an interrupted
    result WITHOUT emitting `agent_spawn`, invoking a process, or recording an
    exit -- there is no run to bookend. `pinned_refusal.RecordRefused` is raised
    there instead where the circuit's own reading, or a whole-state write of it,
    meets a pinned comment admission refuses; a strict edit that meets one
    refuses the launch. An exception out of `run_agent` propagates, with
    `agent_spawn` emitted and no `agent_exit` behind it.

    The result carries the identity of the process it came from
    (`AgentResult.invocation`), and its parsed `usage` where the parse did not
    fail. Its usage is accounted before it is returned
    (`usage_checkpoint.checkpoint`): an accounting that did not settle leaves
    the result `unaccounted` and the caller's state withheld from every
    whole-state write.
    """
    if request is not None and request_fields:
        raise TypeError("pass either request or keyword request fields, not both")
    run_request = request or _run_requests._AgentRunRequest(**request_fields)
    started = _run_circuit._charge_launch(gh, budget, run_request.launch)
    if started is None:
        return _run_circuit._refused_run()
    launch = _run_reporting._launched(run_request)
    gh.emit_event(
        "agent_spawn",
        issue_number=budget.issue.number,
        stage=run_request.stage,
        agent=run_request.backend,
        agent_role=run_request.agent_role,
        session_id=run_request.resume_session_id,
        review_round=run_request.review_round,
        retry_count=run_request.retry_count,
    )
    agent_result = _agent_runner.run_agent(
        run_request.backend,
        run_request.prompt,
        run_request.cwd,
        options=run_request.run_options,
    )
    agent_result.invocation = _invocations.minted(started, budget.issue.number)
    triggered_skills = _run_reporting._record_tracked_agent_exit(
        gh, budget.issue.number, run_request, agent_result, launch,
    )
    _run_reporting._emit_triggered_skills(
        gh, budget.issue.number, run_request, triggered_skills,
    )
    agent_result.unaccounted = not _usage_checkpoint.checkpoint(
        gh, budget.issue, budget.state, agent_result,
    ).settled
    if agent_result.unaccounted:
        budget.state.withheld = True
    return agent_result
