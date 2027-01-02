# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which replies on a parked thread only the park's own road may consume.

Two parks of the late size gate are each ended by a command its own road
classifies, and a developer handed that command would spend it as guidance. The
park reasons and the two reservations are here, below the gate and the resume
that leaves those commands alone. The measurement park's road asks its
reservation too; the authorization park's reads the command off the thread for
itself (`late_command`), through the same `messages` parser. What ends each
park, and why a reservation defers the whole tick, are in
`docs/state-machine.md#pinned-state` ("HITL park").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import messages as _messages

# The park an adjudicated candidate takes when nothing on the record says a
# human agreed to publish it.
PARK_UNAUTHORIZED_EXEMPTION = "late_unauthorized_exemption"

# The park a candidate takes when its size could not be read.
PARK_MEASUREMENT_FAILED = "late_measurement_failed"


def _reserved_for_the_authorization_park(reply, state: PinnedState) -> bool:
    """Whether this reply is a command only the authorization park's own road may consume.

    Whether it is the LAST fresh reply is the caller's to ask, and it has to.

    Asked only while the park is standing. On any other issue the command is
    prose like anything else, and a reply nothing may ever consume is one
    that would sit in every later batch forever.
    """
    if not _stands(state, PARK_UNAUTHORIZED_EXEMPTION):
        return False
    return _messages._authorized_oversized_candidate(reply) is not None


def _reserved_for_the_measurement_park(replies: list, state: PinnedState) -> bool:
    """Whether this batch is one only the measurement park's own road may consume.

    ALL of them, which is this park's own rule rather than the last-reply one
    the authorization command is read by. A reading is retried by a reply that
    asks for nothing else; a batch carrying real words is guidance, and the
    ordinary resume feeding it to the developer is exactly what it is owed.
    """
    if not _stands(state, PARK_MEASUREMENT_FAILED):
        return False
    if not _messages._parse_orchestrator_continue(replies):
        return False
    return all(
        _messages._is_bare_orchestrator_continue(reply) for reply in replies
    )


def _stands(state: PinnedState, reason: str) -> bool:
    """Whether the issue is waiting on a human under this park."""
    if state.get(_pinned_keys.PARK_REASON) != reason:
        return False
    return bool(state.get(_pinned_keys.AWAITING_HUMAN))
