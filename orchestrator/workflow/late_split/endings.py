# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a cycle's ending leaves behind, past the write that clears it.

Two records, kept together because they answer the same question from the two
ends a generation can stop at, and kept OUTSIDE `LATE_STATE_KEYS` for the one
reason both exist: clearing late mode is defined as dropping exactly the
generation's own group, and each of these is a fact about that generation
which has to outlive the drop. A key inside the group would be taken by the
same write it is written in.

What each record is for, and the three ways the terminal is proved, is in
`docs/state-machine.md#pinned-state` ("Late generation state").

Every field here is read through the domain's own readers, so a hand-edited
identity or a `"true"` string reads back as no ending at all -- which refuses
a restart rather than authorizing one on a value anybody could have typed.
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values

LATE_RETIRED_CYCLE_ID = "late_retired_cycle_id"

LATE_TERMINAL_CYCLE_ID = "late_terminal_cycle_id"

LATE_TERMINAL_CONFIRMED = "late_terminal_confirmed"


def read_retired_cycle(state: PinnedState) -> int | None:
    """The cycle a retirement dropped off this record, if one did.

    Read through the domain's own identity reader, so a hand-edited value
    reads back as no retirement at all rather than as a cycle nothing can be
    correlated with.
    """
    return _pinned_values.as_identity(state.get(LATE_RETIRED_CYCLE_ID))


def record_retired_cycle(state: PinnedState, cycle_id: int) -> None:
    """Say which cycle the write that clears late mode is dropping."""
    state.set(LATE_RETIRED_CYCLE_ID, int(cycle_id))


def clear_retired_cycle(state: PinnedState) -> None:
    """Drop the retirement correlation, leaving every other field alone."""
    state.state_data.pop(LATE_RETIRED_CYCLE_ID, None)


def terminal_confirmed(state: PinnedState, cycle_id: int) -> bool:
    """Whether THIS cycle's terminal is recorded as proved on the issue.

    Both halves, and the identity first: a flag left by an earlier cycle says
    nothing about this one, and an issue reaches a terminal more than once.
    """
    if _pinned_values.as_identity(state.get(LATE_TERMINAL_CYCLE_ID)) != cycle_id:
        return False
    return _pinned_values.as_flag(state.get(LATE_TERMINAL_CONFIRMED))


def record_terminal(
    state: PinnedState, cycle_id: int, *, confirmed: bool,
) -> None:
    """Record which cycle the terminal is about, and whether it is proved.

    The unconfirmed write is the decision, made durable before the label it
    carries out; the confirmed one is the receipt. An unconfirmed record
    DROPS the flag rather than leaving it.
    """
    state.set(LATE_TERMINAL_CYCLE_ID, int(cycle_id))
    if confirmed:
        state.set(LATE_TERMINAL_CONFIRMED, True)
    else:
        state.state_data.pop(LATE_TERMINAL_CONFIRMED, None)
