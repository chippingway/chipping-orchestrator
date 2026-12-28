# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Route cancelled late cycles through guarded cleanup and terminal reconciliation.

A cancelled cycle is never dispatched to an ordinary stage. Hard-skip
controls retain its mark while deferring effects, and the rejected terminal
is written only after all external obligations are settled. The ending and
where it may be written are in `docs/state-machine.md#stage-handlers`
("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import (
    client as _client,
    labels as _labels,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.late_split import (
    endings as _endings,
    models as _late_models,
    state as _late_state,
)
from orchestrator.workflow.stages.decomposition import (
    late_cancellation_cleanup as _late_cancellation_cleanup,
    late_cancellation_terminal as _late_cancellation_terminal,
    late_close_observation as _late_close_observation,
)
from orchestrator.workflow.state import WorkflowLabel
from orchestrator.workflow.transition_guard import is_allowed_transition

log = logging.getLogger("orchestrator.workflow")

# The two labels a cancelled cycle's own decomposer can leave its owner on: a
# run spawned before the close writes one of them as its ordinary outcome, and
# a close observed inside that run lands ahead of it. Neither declares an edge
# to `rejected`, so the terminal an owner left there earns is one the graph
# alone would refuse and nothing else would ever write.
_RELABELLED_MID_ENDING = (WorkflowLabel.READY, WorkflowLabel.BLOCKED)


def _reconcile_closed_owner(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
) -> None:
    """End one late cycle whose owner is gone, as far as this visit can.

    The closed half of the ending: the reconciliation below, and then the
    terminal, which is asked last and of what the whole pass left.
    """
    settled = _late_cancellation_cleanup._reconciled(gh, spec, issue, state, generation)
    _late_cancellation_terminal._retired(gh, issue, state, settled)


def _refuses_cancelled(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: str | None,
    state: _pinned_state.PinnedState,
) -> bool:
    """Whether this issue is a cancelled cycle's ending and nothing else.

    A cancelled cycle is refused whatever its label, the unlabeled state
    included, and its ending runs here instead; `_ends_here` decides where the
    terminal may be written. A reopened owner that settles is retired exactly as a
    closed one is, and left open, since closing an issue a human just reopened
    is not this owner's to do.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present:
        generation = _late_close_observation._retired_close_adopted(gh, spec, issue, state)
        if generation is None:
            return False
    generation = _late_close_observation._closed_under_a_label(gh, issue, state, generation)
    generation = _late_close_observation._inherited_close(gh, spec, issue, state, generation)
    if not generation.cancelled:
        return False
    log.warning(
        "repo=%s issue=#%s wears %r over a cancelled late cycle; settling "
        "that cycle rather than dispatching the issue",
        spec.slug, issue.number, label,
    )
    if _parked_ending(spec, issue):
        return True
    settled = _late_cancellation_cleanup._reconciled(gh, spec, issue, state, generation)
    _late_cancellation_terminal._terminal_proved(gh, issue, state, settled)
    _late_cancellation_terminal._terminal_recovered(gh, issue, label, state, settled)
    if _ends_here(state, settled, label):
        _late_cancellation_terminal._retired(gh, issue, state, settled)
    return True


def _parked_ending(spec: _config_models.RepoSpec, issue: Issue) -> bool:
    """Whether a control label defers everything past the mark.

    The MARK is not deferred with it, and is already down by the time this is
    asked.
    """
    skip_label = _labels.hard_skip_control_label(issue)
    if skip_label is None:
        return False
    log.info(
        "repo=%s issue=#%s has %r over a cancelled late cycle; the mark "
        "stands and everything it owes waits for the label to come off",
        spec.slug, issue.number, skip_label,
    )
    return True


def _ends_here(
    state: _pinned_state.PinnedState,
    generation: _late_models.LateGeneration,
    label: str | None,
) -> bool:
    """Whether the cycle's terminal may be written from where the issue is.

    Wherever the transition graph declares the edge to `rejected`, from the
    `ready` and `blocked` the cycle's own decomposer leaves, and unlabeled
    only while the record holds no proof the terminal was applied.
    """
    if label is None:
        return not _endings.terminal_confirmed(state, generation.cycle_id)
    if label in _RELABELLED_MID_ENDING:
        return True
    return is_allowed_transition(label, WorkflowLabel.REJECTED)
