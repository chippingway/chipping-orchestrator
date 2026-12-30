# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Fresh pinned reads and durable state writes at the agent-launch charge boundary.

Only fields this circuit changed are merged back into the caller state, keeping
what it staged on any other. What refuses a launch, and what a launch owed once is
held to, are in `docs/state-machine.md#pinned-state` ("The agent-run
circuit")."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github import pinned_refusal as _pinned_refusal
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    pinned_adoption as _adoption,
    record_admission as _record_admission,
    run_ledger as _run_ledger,
)

log = logging.getLogger("orchestrator.workflow")


# Absence, as a value the merge below can compare against. `None` is a field a
# pinned state legitimately carries, so it cannot stand for one that is not
# there.
_UNSET = object()

# What a launch whose charge meets a record admission refuses does about it.
_CHARGE_ABANDONED = "abandoning the launch and the stage handler that asked for it"


@dataclass(frozen=True)
class OwedLaunch:
    """A launch owed exactly once, and what else it stands on.

    `at` is the lifetime run count it is owed at, which its start records
    (`run_ledger_values.AGENT_RUN_OWED_STARTED`). `resolves` makes the requests
    its standing takes beyond the pinned comment, ahead of the start, and
    `stands` judges each reading of the comment the charge is written from, the
    one its start is written over last. False from either refuses the launch,
    and None for either asks nothing.

    `pays` stages whatever else the launch's charge pays -- a manifest
    correction's daily retry -- on the reading the charge is written over, so
    both land in the one write: a launch whose disposition is never written
    still counts it, and a charge reserved and never started has paid it
    already for whichever tick starts it. False refuses the charge with
    nothing written; None pays nothing more.

    `strict` lands the charge and the start each only over the very reading it
    was decided on (`record_admission.strictly_written`), for a caller whose
    `stands` asks the issue behind that reading, with `resolves` asked again
    before each edit. An edit not known to have landed refuses the launch and
    withholds the caller's state (`_lands`). False keeps the whole-state write
    every other launch takes.
    """

    at: int
    resolves: Callable[[], bool] | None = None
    stands: Callable[[PinnedState], bool] | None = None
    pays: Callable[[PinnedState], bool] | None = None
    strict: bool = False


@dataclass(frozen=True)
class AgentRunBudget:
    """What a launch has to name for its charge to be askable at all.

    The `issue` is what a charge is written on, what a park is taken against,
    and what a notice is said to. The `state` is the caller's own in-memory
    object, which the charge is merged back into.

    `owed` is for a caller whose launch is owed exactly once, and names the
    count it is owed at and what else it stands on; None for every launch
    owed however often it is asked for.

    `spends` stages what the launch uses up by starting -- an authorization
    its caller may honor for one started run only -- on the reading the start
    is written over, so both land in the one write a process follows. None
    spends nothing.
    """

    issue: Issue
    state: PinnedState
    owed: OwedLaunch | None = None
    spends: Callable[[PinnedState], None] | None = None

    @property
    def owed_at(self) -> int | None:
        """The lifetime run count the launch is owed at, where it is owed exactly once."""
        return None if self.owed is None else self.owed.at

    def made_elsewhere(self, durable: PinnedState) -> bool:
        """Whether `durable` shows the launch this budget is owed once already made by another road.

        A start standing at `owed_at` (`run_ledger.owed_start_stands`) shows it,
        save where one stands on the caller's own state: a start this circuit saw
        land is merged back onto that state, so a recovery prompt recognizes the
        caller's own start.
        """
        owed_at = self.owed_at
        if owed_at is None:
            return False
        own = _run_ledger.owed_start_stands(self.state, owed_at)
        return not own and _run_ledger.owed_start_stands(durable, owed_at)

    @property
    def strict(self) -> bool:
        """Whether the charge and start land only over the readings they were decided on (`OwedLaunch.strict`)."""
        return self.owed is not None and self.owed.strict

    def pays(self, durable: PinnedState) -> bool:
        """Whether what else the launch owed once pays beside its charge is staged on `durable` (`OwedLaunch.pays`).

        Every other launch pays nothing more.
        """
        owed = self.owed
        return owed is None or owed.pays is None or owed.pays(durable)


def _durable_state(gh: GitHubClient, issue: Issue) -> PinnedState | None:
    """The pinned state a charge may be written onto, or None where it could not be read.

    A pinned comment admission refuses reads back empty, as an issue that has
    spent nothing does, so this RAISES (`pinned_refusal.RecordRefused`) rather
    than answering.
    """
    try:
        durable = gh.read_pinned_state(issue)
    except Exception:
        log.exception(
            "issue=#%d could not be read for the agent-run charge its next "
            "launch owes; invoking nothing this tick",
            issue.number,
        )
        return None
    if _record_admission.refuses(durable, _CHARGE_ABANDONED):
        raise _pinned_refusal.RecordRefused(f"issue #{issue.number} refused admission at its agent-run charge")
    return durable


def _persist(
    gh: GitHubClient,
    budget: AgentRunBudget,
    durable: PinnedState,
    recorded: dict,
) -> bool:
    """Write one staged phase of the charge, and hand it to the caller where it landed.

    `recorded` is what the durable state carried before the phase was staged
    on it. A write that is not known to have landed answers False with nothing
    merged, the writer's quiet refusals included (`record_admission.written`),
    since the reservation and the start are each a write a process may only
    follow. `pinned_refusal.RecordRefused` propagates, so the handler is
    abandoned rather than told only that nothing was invoked.
    """
    try:
        landed = _lands(gh, budget, durable)
    except _pinned_refusal.RecordRefused:
        raise
    except Exception:
        log.exception(
            "issue=#%d could not record the agent run its next launch is "
            "charged; invoking nothing rather than spawning a run the ledger "
            "would never see",
            budget.issue.number,
        )
        return False
    if not landed:
        log.error(
            "issue=#%d its pinned comment took no record of the agent run its "
            "next launch is charged; invoking nothing rather than spawning a "
            "run the ledger would never see",
            budget.issue.number,
        )
        return False
    _merge_circuit_fields(recorded, durable, budget.state)
    return True


def _lands(gh: GitHubClient, budget: AgentRunBudget, durable: PinnedState) -> bool:
    """Write `durable` whole -- for a strict launch only over the comment it was read as; whether it is confirmed.

    A strict edit (`record_admission.strictly_written`) not known to have
    landed withholds the caller's state as well as `durable`: the caller read
    the comment no later than `durable` did, so its own whole-state write would
    put back whatever moved just the same.
    """
    if not budget.strict:
        return _record_admission.written(gh, budget.issue, durable)
    if _record_admission.strictly_written(gh, budget.issue, durable, still=budget.owed.resolves):
        return True
    budget.state.withheld = True
    return False


def _announces(gh: GitHubClient, budget: AgentRunBudget, durable: PinnedState) -> bool:
    """Whether a park `durable` just landed may be announced: always, save for a strict launch.

    A strict launch's park is said only where its caller's requests
    (`OwedLaunch.resolves`) and then the comment, read once more as that
    park's write left it, still stand (`record_admission.stands`). A moved or
    replaced comment withholds the caller's state as well as `durable`.
    """
    if not budget.strict:
        return True
    if _record_admission.stands(gh, budget.issue, durable, budget.owed.resolves):
        return True
    if durable.withheld:
        budget.state.withheld = True
    return False


def _merge_circuit_fields(
    recorded: dict, durable: PinnedState, state: PinnedState,
) -> None:
    """Carry this owner's own writes onto the state the caller still holds.

    Scoped by what changed on the durable state since it was read, the only
    definition of "this owner's fields" that stays true as the park beside it
    grows a field. Everything else the durable state carries is left alone: the
    caller's copy may hold a staged edit of the same field, and this is not the
    write that decides it.

    The pinned comment's identity travels with them where the caller has none.
    An issue whose state was created by this write is one the caller would
    otherwise pin a second comment for.
    """
    laid = [
        key for key in set(recorded) | set(durable.state_data)
        if durable.state_data.get(key, _UNSET) != recorded.get(key, _UNSET)
    ]
    _adoption.lays_back(state, durable, laid)
    if state.comment_id is None:
        state.comment_id = durable.comment_id
