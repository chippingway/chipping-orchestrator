# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The reading one candidate gets, taken fresh or acted on from the record.

The two roads into a count, and they are one owner because they end in the
same place: whatever a candidate's size turns out to be, the verdict is
settled by `late_verdict` and a reading that did not happen is parked by
`late_parks`. What differs is only where the pair came from. Why a fresh
pair is frozen before it is counted is in
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.git.measurement import additions as _additions
from orchestrator.workflow.late_split import events as _events
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_freeze as _freeze,
    late_gate_models as _late_gate_models,
    late_park_notices as _late_park_notices,
    late_parks as _parks,
    late_verdict as _verdict_owner,
)


def _reconciled_measurement(
    gate: _late_gate_models._Gate, recorded: LateGeneration,
) -> bool:
    """Act on a measurement this issue already took, or park on what is left.

    A recorded count is settled only past `late_freeze._refrozen_base`, and a
    record too damaged to act on or a base this host cannot show is never read
    as an answer. The verdict is settled on the record that proof hands back
    rather than the one it was asked about, since a base reached after a retry
    lost readings for it ends that run, and the record carrying the end is the
    one the write behind the verdict has to be made from.
    """
    refrozen = _freeze._refrozen_base(gate, recorded)
    if refrozen is None:
        return True
    return _verdict_owner._settled(gate, refrozen)


def _freshly_measured(
    gate: _late_gate_models._Gate, recorded: LateGeneration, candidate_sha: str,
) -> bool:
    """Freeze the pair, count between it, and act on what came back."""
    frozen = _freeze._frozen_pair(gate, recorded, candidate_sha)
    if frozen is None:
        return True
    counted = _additions._count_added_lines(
        gate.worktree, frozen.base_sha, frozen.candidate_sha,
    )
    if not counted.is_measured:
        return _parks._unmeasured(
            gate, frozen, counted.failure, counted.detail,
        )
    measured = replace(frozen, additions=counted.additions)
    _late_park_notices._emit(
        gate, measured,
        _events.LateEvent(family=_events.LateEventFamily.MEASUREMENT),
    )
    return _verdict_owner._settled(gate, measured)
