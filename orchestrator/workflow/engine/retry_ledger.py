# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Daily retry charges, bounded continuations, and expiry of the 24h window.

Everything here is decided and charged in memory. The accounting, what a
standing park refuses, and what a grant is worth are in
`docs/state-machine.md#pinned-state` ("The retry budget")."""
from __future__ import annotations

from datetime import UTC, datetime

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    park_notices as _park_notices,
    retry_park_state as _retry_park_state,
    retry_values as _retry_values,
    usage as _usage,
)


def _consume_retry_slot(state: PinnedState, *, stage: str) -> _retry_values.RetryDecision:
    """Decide whether a spawn may run, and charge it to `state` when it may.

    A standing retry-cap park is the first thing asked and it refuses on its
    own, ahead of the grant, the cap, and the window. Below it, an issue a
    continuation has bought attempts for is answered from those attempts alone
    (`_spend_granted_attempt`), and every other one by the setting. An unbounded
    budget (`MAX_RETRIES_PER_DAY <= 0`) allows everything, keeps no accounting,
    and drops what it finds. A bounded budget opens its window at the first
    counted attempt and reopens it once 24h have passed (`_window_is_over`).

    A refusal changes nothing in `state`; the park it implies is the caller's to stage.
    """
    if _park_notices.stands(state, _retry_park_state.RETRY_CAP_PARK):
        return _retry_values.RetryDecision(
            False, stage, _bound_in_force(state),
            int(state.get(_pinned_keys.RETRY_COUNT) or 0),
            state.get(_pinned_keys.RETRY_WINDOW_START),
        )
    granted = _granted_attempts(state)
    if granted is not None:
        return _spend_granted_attempt(state, stage, granted)
    bound = config.MAX_RETRIES_PER_DAY
    if bound <= 0:
        state.state_data.pop(_pinned_keys.RETRY_WINDOW_START, None)
        state.state_data.pop(_pinned_keys.RETRY_COUNT, None)
        return _retry_values.RetryDecision(True, stage, bound, 0, None)
    if _window_is_over(state):
        state.set(_pinned_keys.RETRY_WINDOW_START, _usage._now_iso())
        state.set(_pinned_keys.RETRY_COUNT, 0)
    spent = int(state.get(_pinned_keys.RETRY_COUNT) or 0)
    window_start = state.get(_pinned_keys.RETRY_WINDOW_START)
    if spent >= bound:
        return _retry_values.RetryDecision(False, stage, bound, spent, window_start)
    state.set(_pinned_keys.RETRY_COUNT, spent + 1)
    return _retry_values.RetryDecision(True, stage, bound, spent + 1, window_start)


def _spend_granted_attempt(
    state: PinnedState, stage: str, granted: int,
) -> _retry_values.RetryDecision:
    """Answer an issue that runs on what a continuation bought it.

    No window is renewed and no cap is read, and a grant with nothing left in it
    refuses. The ordinary counter is charged beside it so the spawn a grant pays
    for is reported like every other one.
    """
    spent = int(state.get(_pinned_keys.RETRY_COUNT) or 0)
    window_start = state.get(_pinned_keys.RETRY_WINDOW_START)
    if granted <= 0:
        return _retry_values.RetryDecision(
            False, stage, _retry_values._GRANTED_ATTEMPTS, spent, window_start,
        )
    state.set(_retry_values.RETRY_CAP_CONTINUED, granted - 1)
    state.set(_pinned_keys.RETRY_COUNT, spent + 1)
    return _retry_values.RetryDecision(
        True, stage, _retry_values._GRANTED_ATTEMPTS, spent + 1, window_start,
    )


def _granted_attempts(state: PinnedState) -> int | None:
    """How many attempts a continuation still owes this issue, if it runs on
    one at all.

    None for an absent or null field alone. Anything else says this issue runs
    on grants: an integer is read into the range a continuation can produce, and
    a value that is not one hands out none. `bool` is refused explicitly, since
    it is an `int` in this language and a `true` would otherwise read as an
    attempt still owed.
    """
    granted = state.get(_retry_values.RETRY_CAP_CONTINUED)
    if granted is None:
        return None
    if isinstance(granted, bool) or not isinstance(granted, int):
        return 0
    return min(max(granted, 0), _retry_values._GRANTED_ATTEMPTS)


def _grant_is_unspent(state: PinnedState) -> bool:
    """Whether a continuation has bought an attempt nothing has taken yet."""
    granted = _granted_attempts(state)
    return granted is not None and granted > 0


def _bound_in_force(state: PinnedState) -> int:
    """The bound this issue's spawns are held to, for the record.

    The attempts a continuation buys where it runs on those, and the configured
    cap everywhere else.
    """
    if _granted_attempts(state) is None:
        return config.MAX_RETRIES_PER_DAY
    return _retry_values._GRANTED_ATTEMPTS


def _window_is_over(state: PinnedState) -> bool:
    """Whether the standing window has run out, or was never readable.

    An absent, unparsable, or offset-free stamp answers True and a new window
    is opened over it: a budget nobody can account for is worse than one
    charged from now, and what stops a runaway is the park rather than
    the clock. A naive stamp is refused rather than compared -- reading one as
    UTC would invent the very fact the comparison turns on, and no writer here
    produces one.
    """
    stamp = state.get(_pinned_keys.RETRY_WINDOW_START)
    if not stamp:
        return True
    try:
        opened = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return True
    if opened.tzinfo is None:
        return True
    return datetime.now(UTC) - opened > _retry_values._WINDOW
