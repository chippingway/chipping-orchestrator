# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a caller's state takes over what a guarded commit landed, or a fresh reading showed.

Either the whole reading (`adopts`) or some of its fields (`lays_back`). What
is laid is the comment's rather than the caller's own move, so the reading the
state last synced with advances over it (`pinned_commit.takes_in`), and a
guarded commit behind counts none of it as staged by the caller.

The state takes a deep copy of what it is handed, never the reading's own
objects: a caller goes on staging on its state, and a reading it shared a
list or a dict with would move with it -- a commit outcome no longer the
record that landed, or a reading a caller compares against no longer the one
it read.
"""
from __future__ import annotations

import copy
from collections.abc import Iterable

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import pinned_commit as _pinned_commit


def adopts(state: PinnedState, reading: PinnedState) -> None:
    """Make `state` hold `reading`'s whole record, and remember it as synced with exactly that.

    For a state replaced by what its own commit landed. Its comment identity,
    flags, and withheld mark are left as they stand. The record is copied as
    `PinnedState.copied` copies one, so a reading nested as deep as admission
    takes is adopted like any other.
    """
    state.state_data = reading.copied().state_data
    _pinned_commit.takes_in(state, reading.state_data)


def lays_back(state: PinnedState, reading: PinnedState, fields: Iterable[str]) -> None:
    """Make `state` carry each of `fields` as `reading` does, dropping each `reading` lacks.

    Every other field `state` holds, staged or not, is left as it stands, and
    so is its synced reading outside `fields`. A state nothing was read into
    is left with no synced reading (`pinned_commit.takes_in`).
    """
    laid = tuple(fields)
    for field in laid:
        if reading.carries(field):
            state.set(field, copy.deepcopy(reading.get(field)))
        else:
            state.state_data.pop(field, None)
    _pinned_commit.takes_in(state, reading.state_data, laid)
