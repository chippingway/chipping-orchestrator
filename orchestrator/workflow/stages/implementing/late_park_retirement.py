# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Retire the measurement, authorization, settled-split, or superseded park being answered.

Each targeted retirement changes only the park whose condition has ended.
A settled split cannot clear an unrelated reason, while supersession
explicitly clears the current wait and its reason together -- save a park
another owner left beside an auto-rebase anchor, which no hold answers.

The parks and what answers each are in `docs/state-machine.md#pinned-state`
("HITL park").
"""
from __future__ import annotations

from orchestrator.git.base_sync import state as _base_sync_state
from orchestrator.github import (
    pinned_state as _pinned_state,
)
from orchestrator.workflow.engine import rewrite_takeover_parks as _takeover_parks
from orchestrator.workflow.late_split import (
    models as _late_models,
)
from orchestrator.workflow.stages.implementing import (
    late_command as _command,
    late_measurement_state as _late_measurement_state,
    state as _state,
)


def _retire_spent_park(state: _pinned_state.PinnedState) -> None:
    """Drop a measurement park this attempt is the answer to, latch and all.

    The reason is durable and so is the flag beside it, so without this a park
    a fresh reading has superseded travels on -- into the stage the
    publication hands the issue to, where it is state describing a step
    nothing is waiting on.

    The LATCH goes with the reason, and it is the half that decides whether
    the reading was worth taking. A reconciliation the dispatcher drives has
    no run behind it to clear the flag, so a pair that measured small would
    retire its record, record the commit as owed a push, and hand the tick to
    a source stage that reads `awaiting_human` and takes its parked road --
    waiting for a reply to a question this very tick answered, while the
    approved commit sits unpushed.

    ONE park is retired here, and every other is left exactly where it
    stands -- a question, a dirty tree, a timeout, and above all the park an
    adjudicated candidate takes when nobody has authorized it
    (`_retire_authorized_park`).
    """
    if state.get(_state._PARK_REASON) == _late_measurement_state.PARK_MEASUREMENT_FAILED:
        state.set(_state._PARK_REASON, None)
        state.set(_state._AWAITING_HUMAN, False)


def _retire_authorized_park(state: _pinned_state.PinnedState) -> None:
    """Drop the authorization park a publication under it is the answer to.

    Retired where the publication is DECIDED rather than on the way into the
    gate, which is the whole of what keeps it apart from the measurement park
    beside it. What this park waits for is a person, and no reading answers a
    person: a tick that lost the base, or one a close ends, would otherwise
    unpark an issue whose operator has not replied, and the exemption nobody
    stands behind would publish on the next poll under nobody's authority at
    all.
    """
    if state.get(_state._PARK_REASON) == _command.PARK_UNAUTHORIZED_EXEMPTION:
        state.set(_state._PARK_REASON, None)
        state.set(_state._AWAITING_HUMAN, False)


def _retire_settled_park(
    state: _pinned_state.PinnedState, recorded: _late_models.LateGeneration,
) -> bool:
    """Drop a measurement park a settled split's own record provoked.

    True where one was standing, so the caller knows it owes the write.

    Only the measurement park is retired, for the reason every other
    retirement of it gives: a question, a rejected child, or a child somebody
    closed by hand is a park with an answer still owed, and this record says
    nothing about any of them.
    """
    if not recorded.split_has_settled:
        return False
    if state.get(_state._PARK_REASON) != _late_measurement_state.PARK_MEASUREMENT_FAILED:
        return False
    _retire_spent_park(state)
    return True


def _retire_superseded_park(state: _pinned_state.PinnedState) -> None:
    """Drop a park the adjudication is taking the issue out of.

    A hold hands every later tick to the late coordinator, and what the issue
    is waiting on from that moment is a verdict rather than whatever the park
    asked a human about. Left standing the flag reaches the coordinator as an
    issue already parked -- its own parked dispatch fires on a mention nobody
    made about the question now open -- and the reason beside it describes a
    step no one is retrying. Every road into a hold either had no park or has
    one this hold supersedes, save one.

    That one is the recovery of an auto rebase a stage's park let through with
    no reply spent (`git/base_sync/eligibility._answers_only_the_anchor`),
    reached with the attempt's anchor still pinned. Its park is neither the
    attempt's nor this domain's, and the hold answers nothing it asked, so it
    stays, flags and all; the dispatcher holds the adjudication behind it until
    a human replies to it (`workflow/engine/rewrite_takeover_parks.py`).
    """
    if state.get(_base_sync_state._PENDING_PUSH_SHA) and _takeover_parks.stands_for_another_owner(state):
        return
    state.set(_state._AWAITING_HUMAN, False)
    state.set(_state._PARK_REASON, None)
