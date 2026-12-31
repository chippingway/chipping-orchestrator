# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer conversations retired for good, and the pins that may not bring one back.

`session`'s rotations retire a transcript for being long or quiet. They drop
the pinned id and nothing remembers it, which is all a healthy conversation
that grew too big needs. A conversation a run showed to have FAILED needs more:
its backend can hand the same id back on a later spawn, publication zeroes the
silent streak, and the rotations zero both counters they read, so a retirement
held in those or in the pin alone can be undone. It is recorded in a field of
its own (`state._DEV_SESSION_RETIREMENT`) instead. What it holds, how a damaged
one reads, and what ends the recovery it owes are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import copy
import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    pinned_adoption as _adoption,
    pinned_commit as _pinned_commit,
    pinned_commit_models as _commit_models,
)
from orchestrator.workflow.stages.implementing import (
    session_read as _session_read,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

_SESSION_IDS = "session_ids"

_REASON = "reason"

_RECOVERY_PENDING = "recovery_pending"

# Why the pin a fresh conversation was owed over is retired, where the record
# owing it says no reason of its own.
_OWED_PIN = "pinned while a fresh conversation was owed"

# Every field a retirement writes: its record, the pin it clears, the command
# its commit carries where the fresh reading has none, and the per-session
# counters it zeroes.
_RETIREMENT_FIELDS = frozenset((
    _state._DEV_SESSION_RETIREMENT,
    _state._DEV_SESSION_ID,
    _state._DEV_AGENT,
    _state._SILENT_PARK_COUNT,
    _state._DEV_RESUME_COUNT,
))


def _retirement(state: PinnedState) -> tuple[list[str], str | None, bool]:
    """The ids retired on this issue oldest first, the last reason, and whether recovery is still owed.

    Read fail-closed: where the record cannot be fully read, every id its
    `session_ids` still names stays retired, a lone string standing in for the
    list included, and a fresh conversation is owed whatever its flag says.
    """
    if not state.carries(_state._DEV_SESSION_RETIREMENT):
        return [], None, False
    stored = state.get(_state._DEV_SESSION_RETIREMENT)
    if not isinstance(stored, dict):
        return [], None, True
    listed = stored.get(_SESSION_IDS)
    retired = [listed] if isinstance(listed, str) and listed else []
    if isinstance(listed, list):
        retired = [session_id for session_id in listed if isinstance(session_id, str) and session_id]
    pending = stored.get(_RECOVERY_PENDING)
    if retired != listed or not isinstance(pending, bool):
        pending = True
    reason = stored.get(_REASON)
    if reason is None or isinstance(reason, str):
        return retired, reason, pending
    return retired, None, True


def _held_retirement(state: PinnedState) -> tuple[list[str], str | None, bool]:
    """The record as `_retirement` reads it, with every pin a fresh conversation is owed over retired too.

    Such a pin is never resumed (`_retired_session_reason`), but nothing names
    it once a road clears or replaces it -- a record nobody can read may name no
    id at all -- so a fresh run handing the same conversation back would be taken
    for the recovery and resumed next. Counted here, it is refused like any
    retired id, and `_clear_dev_session_pins` and `_pin_dev_session` record it
    before the pin goes.
    """
    retired, reason, pending = _retirement(state)
    pinned = _session_read._pinned_session_id(state) if pending else None
    if pinned and pinned not in retired:
        return [*retired, pinned], reason or _OWED_PIN, pending
    return retired, reason, pending


def _retired_session_reason(state: PinnedState, session_id: str | None) -> str | None:
    """Why the record forbids resuming the pinned `session_id`, or None where it does not."""
    if session_id is None:
        return None
    retired, reason, pending = _retirement(state)
    if session_id in retired:
        return f"conversation retired ({reason})"
    if pending:
        return f"a fresh conversation is owed ({reason})"
    return None


def _clear_dev_session_pins(state: PinnedState) -> None:
    """Clear the pinned dev session id and both per-session counters.

    Leaves the stored `dev_agent` spec untouched: the fresh spawn that follows
    replays it whole.

    Clearing the pin leaves no record of the dropped session anywhere, so
    where a fresh conversation is owed the record names the pin first
    (`_held_retirement`), spelled readable as it goes. A pin dropped with
    nothing owed is recorded nowhere.
    """
    retired, reason, pending = _held_retirement(state)
    if pending:
        state.set(_state._DEV_SESSION_RETIREMENT, {
            _SESSION_IDS: retired, _REASON: reason, _RECOVERY_PENDING: True,
        })
    state.set(_state._DEV_SESSION_ID, None)
    state.set(_state._SILENT_PARK_COUNT, 0)
    state.set(_state._DEV_RESUME_COUNT, 0)


def _retire_dev_session(state: PinnedState, session_id: str | None, reason: str) -> None:
    """Record `session_id` as retired for good, owe a fresh conversation, and clear the pins.

    None is a failed run that named no conversation, and retires the one the
    pin holds in its place, which cleared unnamed could be pinned again.
    A conversation the record already names is not retired a second time: a
    recovery that has since pinned a distinct conversation keeps it, and only
    a pin naming the retired id again is cleared. The pin is cleared before
    the record owes a fresh conversation, so a pin is recorded beside a named
    `session_id` only where an earlier retirement already owed one over it.
    """
    if session_id and session_id in _retirement(state)[0]:
        if session_id == _session_read._pinned_session_id(state):
            _clear_dev_session_pins(state)
        return
    named = session_id or _session_read._pinned_session_id(state)
    _clear_dev_session_pins(state)
    retired = _retirement(state)[0]
    if named and named not in retired:
        retired.append(named)
    state.set(_state._DEV_SESSION_RETIREMENT, {
        _SESSION_IDS: retired, _REASON: reason, _RECOVERY_PENDING: True,
    })


def _pin_dev_session(state: PinnedState, session_id: str | None) -> bool:
    """Pin the conversation a fresh spawn returned, with its own resume budget; whether it was pinned.

    A spawn that returned no id, or handed a retired id back, pins nothing and
    leaves any recovery owed. A distinct id ends the recovery; the ids already
    retired stay recorded, the pin the recovery was owed over among them
    (`_held_retirement`). A refused id that is still pinned -- an unparked
    tick's first spawn runs fresh beside whatever the comment pinned -- is
    unpinned.
    """
    retired, reason, pending = _held_retirement(state)
    if not session_id or session_id in retired:
        if pending:
            log.info(
                "dev session %r is not a fresh conversation; recovery from the retired one stays pending",
                session_id,
            )
        if session_id and session_id == _session_read._pinned_session_id(state):
            _clear_dev_session_pins(state)
        return False
    if pending:
        _clear_dev_session_pins(state)
        state.set(_state._DEV_SESSION_RETIREMENT, {
            _SESSION_IDS: retired, _REASON: reason, _RECOVERY_PENDING: False,
        })
    state.set(_state._DEV_SESSION_ID, session_id)
    state.set(_state._DEV_RESUME_COUNT, 0)
    return True


def _commit_dev_session_retirement(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    session_id: str | None,
    reason: str,
) -> _commit_models.CommitOutcome:
    """Retire `session_id` on the tick's `state` and land that retirement alone on the pinned comment.

    For a caller whose own whole-state write may never happen -- a live pause,
    a refused disposition -- and whose state carries moves that are not the
    retirement's to publish: a watermark staged over consumed replies, a park
    it was about to clear. The retirement is staged over a fresh reading and
    committed owning only `_RETIREMENT_FIELDS`. The command the tick pinned
    before its run rides along where the comment has none yet, since the
    conversation being retired ran under it and the recovery has to run under
    it too. Every conversation `state` records as retired is retired over that
    reading too: the tick may have retired one on its state alone and never
    written it. A retirement handed no conversation names the one that reading
    pins as well, since the comment may pin one the tick never read.

    `state` carries the retirement whatever the commit answers. A commit that lands puts every field it owns on
    `state` as the comment now spells it, leaving the rest of what the tick staged alone: the comment's record
    can name a conversation another road retired since the tick read it. Any other outcome is answered for the
    caller to weigh; an edit nobody confirmed may have landed.
    """
    _retire_dev_session(state, session_id, reason)
    fresh = _pinned_commit.reread(gh, issue, _commit_models.PinnedCommit.capture(state))
    if isinstance(fresh, _commit_models.CommitOutcome):
        return fresh
    staged = PinnedState(comment_id=fresh.comment_id, state_data=copy.deepcopy(fresh.state_data))
    if not staged.get(_state._DEV_AGENT) and state.get(_state._DEV_AGENT):
        staged.set(_state._DEV_AGENT, state.get(_state._DEV_AGENT))
    if not session_id:
        _retire_dev_session(staged, None, reason)
    for retired_id in _retirement(state)[0]:
        _retire_dev_session(staged, retired_id, reason)
    _retire_dev_session(staged, session_id, reason)
    outcome = _pinned_commit.commit(
        gh, issue, _commit_models.PinnedCommit.capture(fresh, owned=_RETIREMENT_FIELDS), staged.state_data,
    )
    if outcome.status is _commit_models.CommitStatus.COMMITTED:
        _adoption.lays_back(state, outcome.reading, _RETIREMENT_FIELDS)
    return outcome
