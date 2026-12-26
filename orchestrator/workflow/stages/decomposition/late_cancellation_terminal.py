# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Write and prove the rejected terminal of a fully settled cancelled cycle.

A terminal is first recorded as owed, then applied, then confirmed.
A later pass may recover confirmation from the orchestrator's own label
history, which is the evidence an operator's restart gesture requires. The
record and its three proof paths are in `docs/state-machine.md#pinned-state`
("Late generation state").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github import (
    client as _client,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.late_split import (
    endings as _endings,
    models as _late_models,
)
from orchestrator.workflow.stages.decomposition import (
    late_cancellation_reading as _late_cancellation_reading,
    late_cancellation_state as _late_cancellation_state,
)
from orchestrator.workflow.state import (
    WorkflowLabel,
)

log = logging.getLogger("orchestrator.workflow")



def _retired(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> None:
    """Hand a settled cycle its terminal, or say what is still holding it.

    An issue already wearing the terminal is left alone rather than written
    again. The sweep does not yield one, so that is the pass driven straight
    at an owner somebody already settled -- and re-setting a label costs a
    write and a second `stage_enter` on a state the issue never re-entered.
    It is asked after the hold rather than before it, so an owner that
    somehow wears the terminal over something still owed says so out loud.

    Written UNGUARDED, because it is not a transition.

    A write GitHub refuses is left for the next visit rather than raised: the
    obligations are settled and recorded by then, and the only thing missing
    is the label that says so -- which is exactly what the unproved decision
    brings this pass back for.
    """
    held = _late_cancellation_reading._outstanding(generation)
    if held:
        log.info(
            "issue=#%d is closed and cancelled, and still owes the remote: "
            "%s; it stays swept until it does not",
            issue.number, ", ".join(held),
        )
        return
    if gh.workflow_label(issue) == WorkflowLabel.REJECTED:
        _terminal_recorded(gh, issue, state, generation)
        return
    _endings.record_terminal(state, generation.cycle_id, confirmed=False)
    _late_cancellation_state._persisted(gh, issue, state, generation)
    try:
        gh.set_workflow_label(issue, WorkflowLabel.REJECTED, guarded=False)
    except Exception:
        log.exception(
            "issue=#%d settled everything its cancelled cycle owed but could "
            "not be moved to rejected; the next sweep writes the label",
            issue.number,
        )
        return
    _terminal_recorded(gh, issue, state, generation)


def _terminal_proved(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> None:
    """Record a `rejected` this pass can SEE on the issue, once."""
    if gh.workflow_label(issue) != WorkflowLabel.REJECTED:
        return
    _terminal_recorded(gh, issue, state, generation)


def _terminal_recovered(
    gh: _client.GitHubClient,
    issue: Issue,
    label: str | None,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> None:
    """Prove a terminal a dead process left unrecorded, off the remote itself.

    Only a `rejected` that is the newest workflow label THIS orchestrator
    applied proves it; every other answer leaves the terminal owed.
    """
    if not _terminal_unproved(label, state, generation):
        return
    if gh.last_workflow_label_applied(issue) != WorkflowLabel.REJECTED:
        return
    log.warning(
        "issue=#%d carried %s for cancelled cycle %d and no pass recorded "
        "it; adopting the remote's own history so the removal an operator "
        "has already made is the one that authorizes a fresh cycle",
        issue.number, WorkflowLabel.REJECTED, generation.cycle_id,
    )
    _terminal_recorded(gh, issue, state, generation)


def _terminal_unproved(
    label: str | None,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> bool:
    """Whether this issue is the one window the remote has to answer for."""
    if label is not None or not generation.is_present:
        return False
    if not generation.cancelled or _late_cancellation_reading._unsettled(generation):
        return False
    return not _endings.terminal_confirmed(state, generation.cycle_id)


def _terminal_recorded(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> None:
    """Write down that this cycle's terminal is on the issue, once.

    An attempt that raised may not reach here.

    Bounded by what it records: a cycle already proved is left alone, so the
    guard that meets a cancelled owner on every dispatch costs a
    pinned write once rather than one per visit.
    """
    if _endings.terminal_confirmed(state, generation.cycle_id):
        return
    log.info(
        "issue=#%d carries %s over cancelled cycle %d; recording the terminal "
        "an operator removes to authorize a fresh one",
        issue.number, WorkflowLabel.REJECTED, generation.cycle_id,
    )
    _endings.record_terminal(state, generation.cycle_id, confirmed=True)
    _late_cancellation_state._persisted(gh, issue, state, generation)
