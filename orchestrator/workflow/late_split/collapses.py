# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a squash says it is about to do, before it destroys the evidence of it.

This module owns the pending-collapse record -- the head a squash replaces,
the base it is rewritten over, and how many commits go in -- read whole or
not at all, and settled into the `handoffs` successor once the rewrite is
finished. Why it goes down before the reset, why it holds three fields, and
why its keys sit outside `LATE_STATE_KEYS` are in
`docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import handoffs as _handoffs

# The head the squash is replacing and the base it is rewritten over, spelled
# here because this is the record's owner and deliberately outside the keys
# `clear_late_generation` drops. The wire names are a compatibility contract
# live issues already carry, so they stay as they are however much history the
# rewrite they describe replaces.
LATE_COLLAPSE_HEAD = "late_collapse_head"

LATE_COLLAPSE_BASE_SHA = "late_collapse_base_sha"

# How many commits go into it.
LATE_COLLAPSE_COUNT = "late_collapse_count"

# What the two recorded ends have to be, at their exact length. An
# abbreviation is not a commit this domain froze, so neither end is a value a
# reset or a lease could be taken on.
_HEX_SHAPES = MappingProxyType({
    LATE_COLLAPSE_HEAD: _formats.COMMIT_LENGTHS,
    LATE_COLLAPSE_BASE_SHA: _formats.COMMIT_LENGTHS,
})

# Everything one pending collapse leaves on the pinned comment, taken as one
# group: it describes one rewrite of one branch, so a record short of any
# member describes a rewrite this issue cannot show the terms of.
_COLLAPSE_KEYS = (*_HEX_SHAPES, LATE_COLLAPSE_COUNT)

# The fewest commits a squash replaces. One is both the branch a squash leaves
# behind and the branch whose single commit is rewritten for its subject, so
# the floor is what a rewrite of nothing at all would claim: a record counting
# no commits describes no rewrite anybody made.
_REWRITTEN_AT_LEAST = 1


@dataclass(frozen=True)
class LateCollapse:
    """One squash this issue began and may not have finished.

    Handed out whole or not at all, so nothing downstream has to decide what
    half of one means.
    """

    head: str
    base_sha: str
    count: int


def carries_pending_collapse(state: PinnedState) -> bool:
    """Whether this comment claims a squash at all.

    Presence rather than truth, and presence of ANY member rather than of all
    of them, `null` included: a record a crash left half written, or one a
    hand edit damaged, claims just as loudly as a whole one.
    """
    return any(key in state.state_data for key in _COLLAPSE_KEYS)


def read_pending_collapse(state: PinnedState) -> LateCollapse | None:
    """Return the squash this issue may not have finished, or None.

    None wherever the record cannot vouch for itself, which is every way it
    can fail to: a field that is missing, a group where only some of them are
    there, an end that is not a whole object id, and a count that is not a
    number of commits a squash replaces.

    A caller that has to tell "no claim" from "a claim nobody can read" asks
    `carries_pending_collapse` beside this, because the two answers owe the
    branch different things: nothing at all, and a refusal.
    """
    recorded = {
        key: _formats.as_hex(state.get(key), lengths)
        for key, lengths in _HEX_SHAPES.items()
    }
    collapsed = _pinned_values.as_identity(state.get(LATE_COLLAPSE_COUNT))
    if not all(recorded.values()) or collapsed is None:
        return None
    if collapsed < _REWRITTEN_AT_LEAST:
        return None
    return LateCollapse(
        head=recorded[LATE_COLLAPSE_HEAD],
        base_sha=recorded[LATE_COLLAPSE_BASE_SHA],
        count=collapsed,
    )


def record_pending_collapse(
    state: PinnedState, head: str, base_sha: str, count: int,
) -> None:
    """Record the squash this branch is about to become, before it becomes it.

    Every field is held to the shape it claims for the reason each pinned end
    in this domain is -- a value that cannot name a commit is not one, and a
    rewrite that replaces no commit at all is not one either -- and writing
    one would move the failure onto a reader whose only move is to publish
    under it.
    """
    for given in (head, base_sha):
        if not _formats.is_hex_of(given, _formats.COMMIT_LENGTHS):
            raise _formats.InvalidLateValue(
                f"a pending collapse is not one ({type(given).__name__})",
            )
    if not _pinned_values.whole_number(count) or count < _REWRITTEN_AT_LEAST:
        raise _formats.InvalidLateValue(
            f"a squash does not replace {count!r} commits",
        )
    state.set(LATE_COLLAPSE_HEAD, head)
    state.set(LATE_COLLAPSE_BASE_SHA, base_sha)
    state.set(LATE_COLLAPSE_COUNT, count)


def clear_pending_collapse(state: PinnedState) -> None:
    """Drop the whole record, leaving every other field alone."""
    for key in _COLLAPSE_KEYS:
        state.state_data.pop(key, None)


def settle_pending_collapse(state: PinnedState, published: str) -> None:
    """End the record of the rewrite, keeping what the label still owes.

    The record does not simply go: it is handed to `handoffs`, which keeps
    the commit the move was made over -- the whole of what the move still
    needs and the only thing that says it is owed. An approval that collapsed
    nothing hands on nothing here, since there was no claim to end; the
    caller records the head that approval's move is owed over itself.

    The clear comes first and the successor second, so the two never stand
    together on the comment a write could land from.
    """
    claimed = carries_pending_collapse(state)
    clear_pending_collapse(state)
    if claimed:
        _handoffs.record_settled_handoff(state, published)
