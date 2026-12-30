# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist and report the park a spent lifetime launch allowance requires.

The park is written before its budget event and its notice, and neither goes
out unless that write is known to have landed. What the park holds, how its
notice is said once, and how far it consumes the thread are in
`docs/state-machine.md#pinned-state` ("Pinned state")."""
from __future__ import annotations

import logging

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    park_notices as _park_notices,
    run_budget as _run_budget,
    run_budget_models as _run_budget_models,
    run_charge_state as _run_charge_state,
    run_limit_state as _run_limit_state,
    run_limit_values as _run_limit_values,
)
from orchestrator.workflow.engine.park_notice_values import NoticeReading
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger

log = logging.getLogger("orchestrator.workflow")


def _park_exhausted(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    state: PinnedState,
    ledger: AgentRunLedger,
    launch: _run_budget_models.AgentRunLaunch,
) -> bool:
    """Stop this issue on its spent ledger, say so once, and answer whether the comment is known to hold the park.

    A park write the comment did not take says nothing at all: over a record
    admission refuses, the whole-state writer raises
    `pinned_refusal.RecordRefused`, which propagates; a quiet refusal -- a
    state the next reading would refuse, a strict edit not known to have landed
    -- answers False, so the caller carries none of it. What saying the notice
    settles is left unwritten in `state`.

    A park already standing and already explained is re-taken silently, and
    recorded as standing rather than said again. The budget stream is told only
    by the tick that TAKES the park, once its write has landed.

    `budget` names the issue the park is taken on, and the launch it refuses:
    a strict one (`run_charge_state.OwedLaunch.strict`) lands and announces the
    park under that launch's own hold (`run_charge_state._lands`, `_announces`).
    """
    issue = budget.issue
    park = _run_limit_state.RUN_LIMIT_PARK
    taken = not _park_notices.stands(state, park)
    if not _run_limit_state._stage_park(state, ledger):
        park.emit(gh, issue, state, _run_limit_values.RunLimitPhase.STANDING)
        return True
    if not _run_charge_state._lands(gh, budget, state):
        log.error(
            "issue=#%d its pinned comment took no record of the park its spent "
            "agent-run allowance owes; saying nothing", issue.number,
        )
        return False
    if taken:
        _run_budget._emit_exhaustion(gh, issue, ledger, launch)
    unsaid = _park_notices.reconcile(gh, issue, state, park) is NoticeReading.UNSAID
    if unsaid and _run_charge_state._announces(gh, budget, state):
        _park_notices.deliver(gh, issue, state, park)
    return True
