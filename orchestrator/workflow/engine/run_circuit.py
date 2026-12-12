# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reserve and start a lifetime agent-run charge before invoking any process.

Only the logical launch holding a reserved charge can reuse it, and a launch
owed once is refused on any reading that shows another road already made it
or that it no longer stands, its start written over a reading taken behind
its charge. The state owner reads and persists each step before its budget
event is emitted; exhaustion parks the issue on that same durable reading and
always refuses invocation. The reading a start landed on is handed back, so the
process it pays for is identified by that charge."""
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

# What a launch that never happened reports as its status. Negative, like
# every other code in this repository that is not an ordinary exit, because
# there was no process to take one from.
_NO_PROCESS_EXIT_CODE = -1


def _refused_run() -> AgentResult:
    """What a launch this owner turned away answers its caller with.

    Marked as an interrupted run because that is what it is to everything
    above: a run with no trustworthy outcome, whose whole contract is that the
    handler returns without writing durable state. Every spawning stage
    already reads that answer through `_ignore_if_interrupted`, so a refusal
    reaches a park, a watermark, and a session record the same way a shutdown
    kill does -- by reaching none of them.

    And marked as never invoked, which a shutdown kill is not. Several stages
    inspect the worktree BEFORE they ask about interruption, on purpose: a run
    the sweep killed can have written before it died, and what it left is an
    operator's to look at whether or not the run counted. A refusal wrote
    nothing, so a tree that is dirty for some older reason is not this
    launch's doing -- and a park taken in its name would overwrite the one
    this owner just recorded with a reason about a process that never existed.
    `_ignore_if_never_invoked` is what those roads ask first.
    """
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
    """The durable reading this launch's charge was started over, or None where it has not paid.

    That reading is what the process about to be invoked is identified by
    (`invocations.minted`): the charge it carries started this one process and
    no other, since only a charge still `reserved` is ever started.

    The whole circuit, in the order its answers have to be taken. The ledger
    is read off durable state rather than off the caller's, because the
    caller's has been carried since the tick's own read and a charge decided
    on a stale count is a ceiling enforced against a number that has moved.

    A charge already standing for this launch is one a previous tick took and
    never spawned, so it is honored rather than charged again -- and honored
    without asking the allowance, since the run it stands for is already paid
    for and refusing it would spend the charge on nothing. Every other launch
    is a new attempt: it is refused where the allowance has nothing left, and
    otherwise reserved, started, and let through.

    A launch owed once is asked first, over that same reading
    (`_owed_stands`): whatever its caller checked was read requests ago, and a
    launch another road started since would otherwise be charged and made a
    second time, while one whose standing moved would be made over what
    nobody owes it. It is refused with nothing written. Its start is written
    over a reading of its own, taken behind the charge
    (`_read_behind_the_charge`).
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
    """Whether a launch owed once is still its caller's to make on `reading`; every other launch is.

    Not where the reading records the start of that very launch, which
    another road made (`AgentRunBudget.made_elsewhere`), and not where the
    caller's own hold says the launch no longer stands on it
    (`OwedLaunch.stands`).
    """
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

    The reading the charge was taken on is a write old by now, long enough
    for another road to start that very launch, or to charge a run of its
    own over the reservation: a start staged over it would write those back
    to what this road read -- a second developer invoked, the count run
    backwards -- so the start is written over the comment read again, and
    only while it still carries this launch's own reservation and the launch
    still stands there (`_owed_stands`). Whatever else the launch stands on
    is resolved first (`OwedLaunch.resolves`), so what lands during those
    requests is on this reading. A refusal starts and invokes nothing, and
    leaves a charge of this launch's own standing unstarted, for the launch it
    was taken for.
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
    """Charge this launch one run, and record the charge if it landed.

    The record follows the write rather than the staging, so what reaches a
    sink is a run this issue durably owes rather than one a refused request
    left it never charged for. Whatever else a launch owed once pays beside
    the charge (`AgentRunBudget.pays`) is staged on the same reading first, so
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
    """Move this launch's charge to the phase a spawn is about to happen in.

    Recorded once per charge rather than once per launch that reached here: a
    launch honoring a reservation an earlier tick left standing pays for no
    new run, so the only budget transition it has to report is this one. A
    launch owed once records the count it was owed at in the same write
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

    The park owner is handed the ledger rather than taking one, so the
    sentence a human is shown quotes the allowance and the spend this launch
    was actually turned away on. It writes the durable half itself, which is
    why the caller's object is merged into afterwards rather than written:
    a refusal is answered with an interrupted run, and the handler above is
    about to return without a write of its own.

    The launch travels with them for the same reason: the park is the whole of
    what an issue's lifetime ends in, and the record it leaves on the budget
    stream is the only place the work the ceiling actually stopped is named.

    A park that could not be taken still refuses the launch. The allowance is
    spent either way, and the poll comes back to a park that was never
    recorded -- while a spawn let through because the announcement failed is a
    run nothing gets back. Nothing of a park the comment did not take is
    carried back to the caller either. A park the writer refused because a
    human edited the record into one admission refuses raises
    `pinned_refusal.RecordRefused`, which is let through, so the handler is
    abandoned rather than told only that nothing was invoked. A strict
    launch's park is held to the reading it was decided on as its charge
    would have been (`run_limit._park_exhausted`).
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
