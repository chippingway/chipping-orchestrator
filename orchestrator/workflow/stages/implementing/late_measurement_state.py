# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read measurement-park ownership and update notice and quiet-retry coordinates.

Only transport failures consume quiet retries. A matching held park keeps
its notice ownership, and a successful reading clears its miss count while
a completed measurement also clears the recorded failure. The fields, the
bound, and the announce-once rule are in `docs/state-machine.md#pinned-state`
("Late generation state").
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.git.measurement.models import MeasurementFailure
from orchestrator.github import (
    pinned_state as _pinned_state,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import reserved_replies as _reserved_replies
from orchestrator.workflow.late_split import (
    models as _late_models,
    state as _late_state,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    state as _state,
)

# The steps a lost reading is retried quietly for, and the only two.
_TRANSPORT_STEPS = frozenset((
    MeasurementFailure.BASE_UNREADABLE,
    MeasurementFailure.BASE_ABSENT,
))


def _stands_over(
    gate: _late_gate_models._Gate, generation: _late_models.LateGeneration,
) -> bool:
    """Whether a human is still waiting on a notice about THIS candidate.

    The recorded candidate has to be this one -- its base is not compared, so
    a retry that learned a base the record lacks still counts; past that the
    latch and the reason answer on the ordinary road, and the member the
    notice named under a held park (`_under_a_held_park`).
    """
    recorded = _late_state.read_late_generation(gate.state)
    if recorded.candidate_sha != generation.candidate_sha:
        return False
    if _under_a_held_park(gate.state):
        return bool(recorded.measurement_failure)
    if not gate.state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return gate.state.get(_pinned_keys.PARK_REASON) == _reserved_replies.PARK_MEASUREMENT_FAILED


def _under_a_held_park(state: _pinned_state.PinnedState) -> bool:
    """Whether this call was entered under a park that will be put back.

    Written before the handoff and dropped after it, so it is on the record
    for exactly the calls the rollback covers -- and for the poll after a
    crash inside one, which puts the park back before any gate is entered
    again. One road writes it, under one park: the operator authorization an
    adjudicated candidate is waiting for.
    """
    held = state.get(_state._HELD_PARK)
    return isinstance(held, dict) and bool(held.get(_pinned_keys.AWAITING_HUMAN))


def _announced(
    generation: _late_models.LateGeneration, failure,
) -> _late_models.LateGeneration:
    """The record a notice naming this step leaves behind."""
    return replace(generation, measurement_failure=failure)


def _one_more_miss(
    generation: _late_models.LateGeneration, failure,
) -> _late_models.LateGeneration:
    """The record one lost reading leaves, where the bound counts it.

    A step outside the bound is handed on untouched, and only the count moves.
    """
    if failure not in _TRANSPORT_STEPS:
        return generation
    return replace(
        generation,
        measurement_miss_count=generation.measurement_miss_count + 1,
    )


def _retries_quietly(missed: _late_models.LateGeneration, failure) -> bool:
    """Whether this miss is one the next tick takes again without a human."""
    return (
        failure in _TRANSPORT_STEPS
        and missed.measurement_miss_count
        <= _state._MEASUREMENT_MISSES_BEFORE_PARK
    )


def _reached(
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """The record a base this host really holds leaves: no miss outstanding.

    A freeze that succeeded is what the count exists to be ended by, and the
    end has to be recorded rather than assumed. Carried past it, readings lost
    to a transport that has since recovered would be spent on the next fault
    instead: a pair that lost three of them and then measured would hand the
    issue to a human on the first hiccup after that.

    The count and only it; `_measured` clears the member beside it.
    """
    return replace(generation, measurement_miss_count=0)


def _measured(
    generation: _late_models.LateGeneration,
) -> _late_models.LateGeneration:
    """The record a reading that HAPPENED leaves: nothing outstanding at all.

    Taken before the verdict settles: the settlement WRITES this record, and an
    oversized candidate's survives the write to be adjudicated from. Cleared
    afterwards instead, the pinned comment would carry a step a human was told
    about into an adjudication where nothing is refusing anything, and the
    announce-once guard would read it as a sentence still standing on a thread
    whose park was retired by this very verdict.
    """
    return replace(
        generation, measurement_miss_count=0, measurement_failure=None,
    )
