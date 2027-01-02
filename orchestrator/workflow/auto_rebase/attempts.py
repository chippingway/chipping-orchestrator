# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist and end the lifecycle of one auto-rebase attempt.

What each member of its record holds, and which crash window it closes, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import attempt_records as _attempt_records, state as _state
from orchestrator.workflow.auto_rebase.models import _AutoRebaseContext

# Everything one auto-rebase attempt puts on the pinned comment, so the step
# that ends it drops the whole record rather than the field it happens to
# name.
_ATTEMPT_KEYS = (
    _state._PENDING_PUSH_SHA,
    *_attempt_records._PENDING_REWRITE_KEYS,
    _state._PENDING_REWRITE_BASE,
    _state._PENDING_ANNOUNCED_SHA,
    _state._PENDING_EVIDENCE_RECEIPT,
    _state._PENDING_ANNOUNCED_EVENT,
    _state._PENDING_RELABELLED,
)


def _clears_the_attempt(state: PinnedState) -> None:
    """Drop the whole record of one auto-rebase attempt.

    Every member goes, each blanked rather than removed: the anchor
    alone would bring a later tick back to an attempt it cannot prove the
    checkout belongs to, and the rest names a commit and a pull request
    nothing is leased to publish onto.

    Staged rather than persisted: what makes the drop durable is the caller's
    own write, which is what lets it land with the route, the park, or the
    receipt it belongs to, or not at all.
    """
    for key in _ATTEMPT_KEYS:
        state.set(key, None)


def _retires_its_park(state: PinnedState) -> bool:
    """Drop a park the attempt's own road left standing; whether one stood.

    Every other park -- a stage's, an adjudication's -- is somebody else's
    question and is left as it is. The flags alone: what the retired park was
    answered with is its caller's to record read.

    Staged like the clear, so it lands with the write that ends the attempt.
    """
    parked = state.get(_pinned_keys.PARK_REASON) in _state._AUTO_REBASE_PARK_REASONS
    if not (state.get(_pinned_keys.AWAITING_HUMAN) and parked):
        return False
    state.clear_park()
    return True


def _records_the_replay(context: _AutoRebaseContext, replayed: str, onto: str) -> None:
    """Write down which commit this attempt produced, and onto which base tip.

    `replayed` is the head the publication is decided from rather than one read
    again here: the worktree is writable between any two reads, and a record
    naming a commit other than the one about to be pushed would vouch for
    neither.

    A blank `onto` goes down as no tip at all.
    """
    context.state.set(_state._PENDING_REWRITE_SHA, replayed)
    context.state.set(_state._PENDING_REWRITE_BASE, onto or None)
    context.gh.write_pinned_state(context.issue, context.state)


def _already_announced(state: PinnedState, local_head: str) -> bool:
    """Whether a finish's mark names this commit, False for a head nobody could read.

    False is no answer that nothing was announced: a mark naming any other
    head, or naming no commit at all, is `_foreign_mark`'s to say.
    """
    recorded = state.get(_state._PENDING_ANNOUNCED_SHA)
    return bool(local_head) and recorded == local_head


def _carries_an_announcement(state: PinnedState) -> bool:
    """Whether a finish on this attempt got as far as announcing something.

    The bare presence of the mark, whichever head it names. No finish announces
    the anchor, so a mark equal to it is a checkpoint something took apart rather
    than an absence, while a null under the key is the record nobody wrote.
    """
    return state.get(_state._PENDING_ANNOUNCED_SHA) is not None


def _foreign_mark(state: PinnedState, local_head: str) -> bool:
    """Whether a mark stands here that does not belong to the head in hand.

    A value that is not that commit, or not a commit at all, is no word that
    nothing was announced.
    """
    if not _carries_an_announcement(state):
        return False
    return not _already_announced(state, local_head)
