# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Ledger snapshots, reservation correlation, and refusal reasons for budget events.

What each field says, and why, is in
`docs/observability.md#analytics-sink-analytics_log_path` ("Agent-run budget
records")."""
from __future__ import annotations

import logging
from typing import Any

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import run_budget_models as _run_budget_models
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")


# How much of a launch fingerprint a reservation id carries. Long enough that
# two launch shapes on one issue cannot collide in practice, short enough to
# stay a correlation label rather than a second identity of its own.
FINGERPRINT_HEAD_LENGTH = 12

# What `remaining` says under an allowance that bounds nothing.
REMAINING_UNLIMITED = "unlimited"


def _label_stage(gh: GitHubClient, issue: Issue) -> str | None:
    """Where the issue is standing, or nothing where that could not be read.

    A read that fails is logged rather than raised, since the write of the
    extension it is taken for has already been asked for and may have landed.
    """
    try:
        return stage_name(gh.workflow_label(issue))
    except Exception:
        log.exception(
            "issue=#%s: the stage an agent-run budget extension happened at "
            "could not be read; recording the transition without one",
            getattr(issue, "number", "?"),
        )
        return None


def _ledger_fields(
    phase: _run_budget_models.BudgetPhase, ledger: AgentRunLedger,
) -> dict[str, Any]:
    """The whole budget reading one transition was taken on."""
    return {
        "phase": phase,
        "configured": ledger.configured,
        "allowance": ledger.allowance,
        "used": ledger.used,
        "remaining": _remaining(ledger),
    }


def _remaining(ledger: AgentRunLedger) -> int | str:
    """What is left of the allowance, or `REMAINING_UNLIMITED` where it bounds nothing."""
    if ledger.remaining is None:
        return REMAINING_UNLIMITED
    return ledger.remaining


def _reservation_id(launch: _run_budget_models.AgentRunLaunch, ledger: AgentRunLedger) -> str:
    """The one charge this record is about, as a single joinable label: `<fingerprint head>-<used>`."""
    head = launch.fingerprint[:FINGERPRINT_HEAD_LENGTH]
    return f"{head}-{ledger.used}"


def _exhaustion_reason(ledger: AgentRunLedger) -> _run_budget_models.ExhaustionReason:
    """Which of the two ways this allowance ran out."""
    if ledger.used > ledger.allowance:
        return _run_budget_models.ExhaustionReason.ALLOWANCE_EXCEEDED
    return _run_budget_models.ExhaustionReason.ALLOWANCE_SPENT
