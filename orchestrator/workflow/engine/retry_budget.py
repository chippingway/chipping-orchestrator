# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist a daily retry-cap park, say its notice, and grant continuation.

The write of a refusal's park is asked for before its notice is said, and a
continuation grants one attempt and takes the park down. What the park holds,
how its notice is said once, and what a grant is worth are in
`docs/state-machine.md#pinned-state` ("The retry budget")."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    park_notices as _park_notices,
    retry_ledger as _retry_ledger,
    retry_park_state as _retry_park_state,
    retry_values as _retry_values,
    usage as _usage,
)
from orchestrator.workflow.engine.park_notice_values import NoticeReading

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class ParkGuard:
    """How a caller that may park only over what it read takes a refused budget's park and its notice.

    `writes` sends the park's durable half from the caller's state -- only over
    the comment the caller read, say (`record_admission.strictly_written`) --
    and answers whether that write was confirmed. `posts` is asked behind the
    notice's thread read and immediately before the notice is posted, whether
    the park as written still stands to be announced.
    """

    writes: Callable[[GitHubClient, Issue, PinnedState], bool]
    posts: Callable[[], bool]


def _stage_retry_cap_park(state: PinnedState, decision: _retry_values.RetryDecision) -> bool:
    """Stage the park an exhausted budget takes, and what it owes a thread, in memory only.

    Returns whether the thread is now owed a sentence. A standing park whose
    notice has been said owes no other, and one whose notice has not keeps it
    verbatim. A standing park takes this refusal's stage only where it has none
    of its own, since a park nobody can name is worse than one named late.
    """
    if not _park_notices.stands(state, _retry_park_state.RETRY_CAP_PARK):
        state.set(_pinned_keys.AWAITING_HUMAN, True)
        state.set(_pinned_keys.PARK_REASON, _retry_values.PARK_RETRY_CAP)
        state.set(_retry_values.RETRY_CAP_STAGE, decision.stage)
        state.set(_retry_values.RETRY_CAP_NOTICE, _retry_park_state._cap_message(decision))
        return True
    if _retry_park_state._park_stage(state) is None:
        state.set(_retry_values.RETRY_CAP_STAGE, decision.stage)
    return _retry_park_state._owed_notice(state) is not None


def _charge_or_park(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    *,
    stage: str,
    guard: ParkGuard | None = None,
) -> bool:
    """Gate a fresh agent spawn, and park the issue itself when it is refused.

    Returns True if the spawn is allowed, any charge staged in `state`; False if
    it is refused. The park's write is then asked for before its notice is
    said, and what saying it settles is left in `state` for the caller's own
    write. A park already standing and explained records its phase and writes
    nothing.

    `stage` is required rather than defaulted. It is what the park is
    attributed to and what the notice quotes, the budget is shared, and a
    default here would be one stage's name answering for another's spawn.

    `guard` is for a caller that may park only over what it read (`ParkGuard`):
    its writer takes the durable half, a park not known to have landed is said
    nothing and its thread is not read, and the notice is posted only where the
    guard, asked right before the post, says the park still stands -- otherwise
    it is left unsaid, for a later replay where the record still owes it. None
    writes the park whole and does not ask whether that write landed.
    """
    decision = _retry_ledger._consume_retry_slot(state, stage=stage)
    if decision.allowed:
        return True
    park = _retry_park_state.RETRY_CAP_PARK
    if not _stage_retry_cap_park(state, decision):
        park.emit(gh, issue, state, _retry_values.RetryCapPhase.STANDING)
        return False
    if guard is None:
        gh.write_pinned_state(issue, state)
    elif not guard.writes(gh, issue, state):
        return False
    unsaid = _park_notices.reconcile(gh, issue, state, park) is NoticeReading.UNSAID
    if unsaid and (guard is None or guard.posts()):
        _park_notices.deliver(gh, issue, state, park)
    return False


def _replay_owed_notice(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Say what a standing retry-cap park is for, if nothing ever did (`park_notices.replay`)."""
    return _park_notices.replay(gh, issue, state, _retry_park_state.RETRY_CAP_PARK)


def _grant_continuation(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Clear a standing retry-cap park and buy it one more attempt, in memory only.

    The `continued` record goes out ahead of the write that lands the grant.
    Whether the caller is entitled to grant it -- that a park stands, and that
    the comment asking is a trusted `/orchestrator continue` -- is the
    caller's to establish.
    """
    _retry_park_state.RETRY_CAP_PARK.emit(gh, issue, state, _retry_values.RetryCapPhase.CONTINUED)
    state.set(_retry_values.RETRY_CAP_CONTINUED, _retry_values._GRANTED_ATTEMPTS)
    state.set(_pinned_keys.RETRY_WINDOW_START, _usage._now_iso())
    state.set(_pinned_keys.RETRY_COUNT, 0)
    state.clear_park()
    state.state_data.pop(_retry_values.RETRY_CAP_STAGE, None)
    _retry_park_state.RETRY_CAP_PARK.settle(state)
