# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reserve and start a lifetime agent-run charge before invoking any process.

Each step is written before its budget event is emitted, and a launch refused
at any of them invokes nothing. What each step is held to, what a launch owed
once is asked, and what a refusal leaves are in
`docs/state-machine.md#pinned-state` ("The agent-run circuit")."""
from __future__ import annotations

import logging

from orchestrator.agents.models import AgentResult
from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    run_budget as _run_budget,
    run_budget_models as _run_budget_models,
    run_charge_state as _run_charge_state,
    run_ledger as _run_ledger,
    run_limit as _run_limit,
)
from orchestrator.workflow.engine.run_budget_models import AgentRunLaunch
from orchestrator.workflow.engine.run_ledger_models import AgentRunLedger

log = logging.getLogger("orchestrator.workflow")

# What a launch that never happened reports as its status. Negative, like a
# timed-out run's, because there was no process to take an ordinary exit from.
_NO_PROCESS_EXIT_CODE = -1


def _refused_run() -> AgentResult:
    """What a launch turned away answers its caller with: interrupted, and never invoked."""
    return AgentResult(
        session_id=None,
        last_message="",
        exit_code=_NO_PROCESS_EXIT_CODE,
        timed_out=False,
        stdout="",
        stderr="",
        interrupted=True,
        invoked=False,
    )


def _charge_launch(
    gh: GitHubClient, budget: _run_charge_state.AgentRunBudget, launch: AgentRunLaunch,
) -> PinnedState | None:
    """The durable reading this launch's charge was started over, or None where nothing may be invoked.

    The ledger is read off durable state rather than off the caller's, because the
    caller's has been carried since the tick's own read and a charge decided
    on a stale count is a ceiling enforced against a number that has moved.

    A charge already standing `reserved` for this launch is honored
    without asking the allowance, since the run it stands for is already paid
    for and refusing it would spend the charge on nothing. Every other launch
    is a new attempt, refused where the allowance has nothing left. Either is
    let through only once each write it needs is confirmed: a refused or
    unconfirmed one invokes nothing, though an unconfirmed one may have landed.

    A launch owed once is asked first, over that same reading
    (`_owed_stands`), and its start is written over a reading of its own, taken
    behind the charge (`_read_behind_the_charge`).
    """
    durable = _run_charge_state._durable_state(gh, budget.issue)
    if durable is None or not _owed_stands(budget, durable):
        return None
    ledger = _run_ledger._read_ledger(durable)
    if not ledger.pending_for(launch.fingerprint):
        if ledger.spent:
            _park_spent(gh, budget, durable, ledger, launch)
            return None
        if not _reserve(gh, budget, durable, launch):
            return None
    if budget.owed is not None:
        durable = _read_behind_the_charge(gh, budget, launch)
    if durable is None or not _start(gh, budget, durable, launch):
        return None
    return durable


def _owed_stands(budget: _run_charge_state.AgentRunBudget, reading: PinnedState) -> bool:
    """Whether a launch owed once is still its caller's to make on `reading`; every other launch is."""
    owed = budget.owed
    if owed is None:
        return True
    if budget.made_elsewhere(reading):
        log.info(
            "issue=#%d the launch its caller owed once was already made by "
            "another road; invoking nothing", budget.issue.number,
        )
        return False
    return owed.stands is None or owed.stands(reading)


def _read_behind_the_charge(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    launch: AgentRunLaunch,
) -> PinnedState | None:
    """The reading a launch owed once is started over, taken behind its charge; None refuses it.

    Whatever else the launch stands on is resolved first
    (`OwedLaunch.resolves`), so what lands during those
    requests is on this reading. A refusal starts and invokes nothing itself,
    and a charge that still stands `reserved` for this launch stays reusable.
    """
    owed = budget.owed
    if owed.resolves is not None and not owed.resolves():
        return None
    fresh = _run_charge_state._durable_state(gh, budget.issue)
    if fresh is None:
        return None
    if not _run_ledger._read_ledger(fresh).pending_for(launch.fingerprint):
        log.info(
            "issue=#%d the charge its caller's launch owed once was taken "
            "under no longer stands unstarted; starting and invoking nothing",
            budget.issue.number,
        )
        return None
    return fresh if _owed_stands(budget, fresh) else None


def _reserve(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    durable: PinnedState,
    launch: AgentRunLaunch,
) -> bool:
    """Charge this launch one run, and record the charge if it is known to have landed.

    Whatever else a launch owed once pays beside the charge
    (`AgentRunBudget.pays`) is staged on the same reading first, so
    the two land in one write; one it cannot pay there charges nothing.
    """
    recorded = dict(durable.state_data)
    if not budget.pays(durable):
        return False
    charged = _run_ledger._reserve_run(durable, launch.fingerprint)
    if not _run_charge_state._persist(gh, budget, durable, recorded):
        return False
    _run_budget._emit_charge(
        gh, budget.issue, _run_budget_models.BudgetPhase.RESERVED, charged, launch,
    )
    return True


def _start(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    durable: PinnedState,
    launch: AgentRunLaunch,
) -> bool:
    """Move this launch's charge to `started` ahead of the spawn, and record it if that is known to have landed.

    A launch owed once records the count it was owed at in the same write
    (`run_ledger_values.AGENT_RUN_OWED_STARTED`), and whatever a launch spends
    by starting (`AgentRunBudget.spends`) is staged into it too -- spent where
    the write lands, even unconfirmed and with nothing invoked behind it.
    """
    recorded = dict(durable.state_data)
    _run_ledger._start_reserved_run(durable, budget.owed_at)
    if budget.spends is not None:
        budget.spends(durable)
    if not _run_charge_state._persist(gh, budget, durable, recorded):
        return False
    _run_budget._emit_charge(
        gh,
        budget.issue,
        _run_budget_models.BudgetPhase.STARTED,
        _run_ledger._read_ledger(durable),
        launch,
    )
    return True


def _park_spent(
    gh: GitHubClient,
    budget: _run_charge_state.AgentRunBudget,
    durable: PinnedState,
    ledger: AgentRunLedger,
    launch: AgentRunLaunch,
) -> None:
    """Stop this issue on the reading the refusal was made on.

    A park that could not be taken still refuses the launch: a spawn let
    through because the announcement failed is a run nothing gets back. Nothing
    of a park that raised, or is not known to have landed, is carried back to
    the caller either. `pinned_refusal.RecordRefused` is let through, as
    `run_charge_state._persist` does.
    """
    recorded = dict(durable.state_data)
    try:
        parked = _run_limit._park_exhausted(gh, budget, durable, ledger, launch)
    except _pinned_refusal.RecordRefused:
        raise
    except Exception:
        log.exception(
            "issue=#%d has spent every agent run it is allowed, and the park "
            "that says so could not be taken; invoking nothing regardless",
            budget.issue.number,
        )
        return
    if parked:
        _run_charge_state._merge_circuit_fields(recorded, durable, budget.state)
