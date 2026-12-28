# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A late agent attempt and the retry accounting its pre-spawn write must omit.

The attempt identity's pinned write is attempted before the process starts,
while its retry charge stays in memory until a completion is recorded.
Close-latch checks
restore the unspent counters before cancellation can write them.

The persisted run and its retry accounting are in `docs/state-machine.md#pinned-state`
("The late run" and "The retry budget").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.stages.decomposition import (
    late_owner as _late_owner,
    late_park_state as _late_park_state,
    late_session as _late_session,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import _LateDisposition, _LateRun

# The per-issue accounting the pre-spawn write leaves as it found it (a null
# field read as absent): every field the shared gate charges a fresh spawn
# against, which is what this has to mirror rather than a subset of. They move
# together -- an expired window is reopened at zero before the count is
# incremented, and the attempt a continuation bought is decremented beside
# that same count -- so a set missing one of them refunds half a spend: the
# run this tick then declines would cost the issue a human's continuation
# while handing its counters back.
_ACCOUNTING_FIELDS = (
    _pinned_keys.RETRY_COUNT, _pinned_keys.RETRY_WINDOW_START, "retry_cap_continued",
)


def _latched_stop(
    context: _LateContext, unspent: dict,
) -> _LateDisposition | None:
    """Ask the close latch with the retry accounting handed back.

    Put on again only where the tick goes on to spawn. Where it stops, the
    accounting stays as the issue had it and the cancellation records exactly
    that.
    """
    spent = _accounting(context.state)
    _apply_accounting(context.state, unspent)
    stopped = _late_owner._latch_stops(context)
    if stopped is None:
        _apply_accounting(context.state, spent)
    return stopped


def _begin(
    context: _LateContext, run: _LateRun, unspent: dict,
) -> None:
    """Record what this run IS, and the phase it reached, before it starts.

    Deliberately NOT the accounting: the write goes out with the counters
    as they stood, and the in-memory increment is put back behind it.
    """
    # Past this point the tick has an agent's answer to report, so a park it
    # takes is news even when it carries the reason the last one did: a second
    # question is a different question. What the retired-park memory quiets is
    # the reconciliation retry that spawned nothing and found the same wall.
    context.retired_park = None
    context.generation = context.generation.at_phase(LatePhase.ADJUDICATING)
    _late_session._record_late_spawn(context.state, run)
    spent = _accounting(context.state)
    _apply_accounting(context.state, unspent)
    _late_park_state._persist(context)
    _apply_accounting(context.state, spent)


def _accounting(state: PinnedState) -> dict:
    """The per-issue retry accounting as it stands, for a write to leave out."""
    return {name: state.get(name) for name in _ACCOUNTING_FIELDS}


def _apply_accounting(state: PinnedState, accounting: dict) -> None:
    """Put the retry accounting back to the values captured.

    A field captured as None -- absent or explicitly null -- is dropped
    rather than written as null, so a round trip keeps every value while
    an explicit null comes back absent.
    """
    for name, counted in accounting.items():
        if counted is None:
            state.state_data.pop(name, None)
        else:
            state.set(name, counted)
