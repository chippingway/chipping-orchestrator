# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist measurement generations and account for the park and command they own.

A new candidate retires the old measurement park in the write that records
its generation and route spends. Spending a held authorization advances
the command watermark monotonically.

The parks and the measurement record are in `docs/state-machine.md#pinned-state`
("HITL park" and "Late generation state").
"""
from __future__ import annotations

import logging

from orchestrator.github import pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.dev_session import reserved_replies as _reserved_replies
from orchestrator.workflow.late_split import models as _late_models, state as _late_state
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_park_retirement as _late_park_retirement,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")



def _recorded_candidate(state: _pinned_state.PinnedState) -> str:
    """The commit this issue's record names, or "" where none does."""
    return _late_state.read_late_generation(state).candidate_sha


def _spends_a_held_reading(state: _pinned_state.PinnedState) -> None:
    """Consume the thread to the boundary a publication handoff staged.

    Dropped whether it was spent or not. A boundary already behind the
    watermark is one the seam consumed for itself on the road that reads the
    thread, and one left standing would be applied to whatever this issue
    parks over next.
    """
    boundary = _pinned_values.as_identity(state.get(_state._HELD_COMMAND))
    state.set(_state._HELD_COMMAND, None)
    if boundary is None:
        return
    reached = _pinned_values.as_identity(
        state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
    ) or 0
    if boundary <= reached:
        return
    log.info(
        "issue candidate published under an authorization the seam never "
        "read; consuming the thread to %d so the command is not taken for "
        "fresh feedback on the stage this issue moves to", boundary,
    )
    state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, boundary)


def _persisted(
    gate: _late_gate_models._Gate, generation: _late_models.LateGeneration,
) -> None:
    """Write the generation this step reached, and the state around it.

    The hold's `late_spends` ride the write only while the pair awaits its
    count, and a measurement park the record moves past goes out in it too.
    """
    _unbound_park(gate.state, generation)
    _late_state.write_late_generation(gate.state, generation)
    if generation.additions is None:
        _late_state.write_late_spends(gate.state, gate.spends.fields)
    gate.gh.write_pinned_state(gate.issue, gate.state)


def _unbound_park(
    state: _pinned_state.PinnedState, generation: _late_models.LateGeneration,
) -> None:
    """Retire a measurement park the record being written moves past.

    Only a park over some OTHER candidate: one taken over the pair still being
    written is exactly the park that has to survive, since the reading it was
    taken for still has not happened. A record that names no candidate at all
    is no claim about which pair is parked, so it leaves the park alone.
    """
    if not generation.candidate_sha:
        return
    if state.get(_pinned_keys.PARK_REASON) != _reserved_replies.PARK_MEASUREMENT_FAILED:
        return
    if _late_state.read_late_generation(state).candidate_sha == (
        generation.candidate_sha
    ):
        return
    _late_park_retirement._retire_spent_park(state)
