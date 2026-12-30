# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Record lifetime run-budget transitions to the audit and analytics streams.

Each sink is guarded independently so one failure cannot cost the other or the
workflow tick. What each phase carries is in
`docs/observability.md#analytics-sink-analytics_log_path` ("Agent-run budget
records")."""
from __future__ import annotations

import logging
from typing import Any

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.observability.analytics.recording import events as _recording_events
from orchestrator.workflow.engine import (
    run_budget_fields as _run_budget_fields,
    run_budget_models as _run_budget_models,
)
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger

log = logging.getLogger("orchestrator.workflow")

# The one family every agent-run budget transition is written under. A wire
# string on both sinks, so an operator's filter and a database column key off
# it.
AGENT_RUN_BUDGET_EVENT = "agent_run_budget"


def _emit_charge(
    gh: GitHubClient,
    issue: Issue,
    phase: _run_budget_models.BudgetPhase,
    ledger: AgentRunLedger,
    launch: _run_budget_models.AgentRunLaunch,
) -> None:
    """Record one phase of the charge a launch took; both phases carry the same fields under a different `phase`."""
    _emit(gh, issue.number, launch.stage, {
        **_run_budget_fields._ledger_fields(phase, ledger),
        "agent_role": launch.agent_role,
        "reservation_id": _run_budget_fields._reservation_id(launch, ledger),
    })


def _emit_exhaustion(
    gh: GitHubClient,
    issue: Issue,
    ledger: AgentRunLedger,
    launch: _run_budget_models.AgentRunLaunch,
) -> None:
    """Record the launch a spent lifetime allowance turned away.

    The reading is the one the refusal was actually made on rather than one
    taken again here, so the record and the sentence the park says to the
    thread quote the same numbers.
    """
    _emit(gh, issue.number, launch.stage, {
        **_run_budget_fields._ledger_fields(_run_budget_models.BudgetPhase.EXHAUSTED, ledger),
        "agent_role": launch.agent_role,
        "reason": _run_budget_fields._exhaustion_reason(ledger),
    })


def _emit_extension(
    gh: GitHubClient, issue: Issue, ledger: AgentRunLedger,
) -> None:
    """Record the ceiling a trusted operator command asked for, which is no proof that its pinned write landed.

    The stage is read off the label the issue is wearing rather than named by
    a caller, because a grant has no launch to take one from.
    """
    _emit(
        gh,
        issue.number,
        _run_budget_fields._label_stage(gh, issue),
        _run_budget_fields._ledger_fields(_run_budget_models.BudgetPhase.EXTENDED, ledger),
    )


def _emit(
    gh: GitHubClient,
    issue_number: int,
    stage: str | None,
    payload: dict[str, Any],
) -> None:
    """Offer one budget record to both sinks, each under its own envelope and its own guard."""
    _emit_audit(gh, issue_number, stage, payload)
    _emit_analytics(gh, issue_number, stage, payload)


def _emit_audit(
    gh: GitHubClient,
    issue_number: int,
    stage: str | None,
    payload: dict[str, Any],
) -> None:
    try:
        gh.emit_event(
            AGENT_RUN_BUDGET_EVENT,
            issue_number=issue_number,
            stage=stage,
            **payload,
        )
    except Exception:
        log.exception(
            "issue=#%s: agent-run budget audit emission failed; continuing",
            issue_number,
        )


def _emit_analytics(
    gh: GitHubClient,
    issue_number: int,
    stage: str | None,
    payload: dict[str, Any],
) -> None:
    try:
        _recording_events.append_record(
            _recording_events.build_record(
                repo=getattr(gh, "_repo_slug", None) or "",
                issue=issue_number,
                event=AGENT_RUN_BUDGET_EVENT,
                stage=stage,
                **payload,
            ),
        )
    except Exception:
        log.exception(
            "issue=#%s: agent-run budget analytics record failed; continuing",
            issue_number,
        )
