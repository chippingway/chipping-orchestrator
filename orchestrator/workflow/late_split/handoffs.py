# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The commit a finished squash still owes its relabel over.

One boundary is left when a rewrite is finished, and this is the record that
covers it: read for a usable value rather than for presence, and dropped
rather than refused. Why it exists, why it freezes nothing, and why its key
sits outside `LATE_STATE_KEYS` are in `docs/state-machine.md#pinned-state`
("Late generation state").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats

# What is left of a collapse once the rewrite itself is over: the commit the
# push put on the pull request, kept until the label behind it has moved.
LATE_COLLAPSE_HANDOFF = "late_collapse_handoff_sha"


def read_settled_handoff(state: PinnedState) -> str:
    """The commit a finished squash still owes its relabel over, or "".

    Held to the same shape every other end in this domain is: a whole object
    id, at its exact length.
    """
    return _formats.as_hex(
        state.get(LATE_COLLAPSE_HANDOFF), _formats.COMMIT_LENGTHS,
    ) or ""


def record_settled_handoff(state: PinnedState, published: str) -> None:
    """Stage the commit the relabel behind a finished collapse is owed over.

    Written where a publication really landed, and a publication whose commit
    is not one this domain froze records nothing.
    """
    if _formats.is_hex_of(published, _formats.COMMIT_LENGTHS):
        state.set(LATE_COLLAPSE_HANDOFF, published)


def clear_settled_handoff(state: PinnedState) -> None:
    """Drop the handoff record, leaving every other field alone."""
    state.state_data.pop(LATE_COLLAPSE_HANDOFF, None)
