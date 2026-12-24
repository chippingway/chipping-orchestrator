# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist a daily retry-cap park, say its notice, and grant continuation.

The ledger decides whether a launch slot is available. A refusal records its
park before notice delivery, and a later held tick replays only the sentence
still owed (`_replay_owed_notice`); both say it through the shared protocol
(`park_notices.py`) over `retry_park_state.RETRY_CAP_PARK`. Continuation grants
one bounded attempt and clears that park alone."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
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

    `writes` lands the park's durable half from the caller's state, answered
    by whether it landed -- only over the comment the caller read, say
    (`record_admission.strictly_written`). `posts` is asked behind the
    notice's thread read and immediately before the notice is posted, whether
    the park as written still stands to be announced.
    """

    writes: Callable[[GitHubClient, Issue, PinnedState], bool]
    posts: Callable[[], bool]


def _stage_retry_cap_park(state: PinnedState, decision: _retry_values.RetryDecision) -> bool:
    """Record the park an exhausted budget takes, and what it owes a thread.

    In memory only, like every other field a refused tick stages: what makes
    it durable is the caller's own write, which is what keeps the park and the
    obligation it carries in one write rather than two.

    Returns whether the thread is now owed a sentence. A park already standing
    whose notice has been said is not announced again -- that repeat is the
    whole failure this protocol exists to stop, and the budget is re-decided
    on every eligible tick, so nothing else would ever stop it. Nor is such a
    park rewritten: the flag, the reason, and the stage under it are already
    what this refusal would say, and the refusal is the same one.

    A park whose sentence was never said is still owed it, and what it is owed
    is the sentence it was taken with -- kept verbatim rather than rewritten
    from this refusal. The obligation is a claim about a comment that may
    already be on the thread, and the thread is searched for exactly the text
    the park recorded: a sentence reworded by a later tick under a different
    stage or a retuned cap would find nothing, post a second notice, and
    attribute the park to a stage that did not take it. Only a standing park
    with no stage of its own -- an issue parked before this field, or hand
    edited out of it -- takes this refusal's, since a park nobody can name is
    worse than one named late.
    """
    if not _park_notices.stands(state, _retry_park_state.RETRY_CAP_PARK):
        state.set(_retry_values._AWAITING_HUMAN, True)
        state.set(_retry_values._PARK_REASON, _retry_values.PARK_RETRY_CAP)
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

    The parking form of the budget, for the stages whose park carries nothing
    of their own. Everything it decides is decided by `_consume_retry_slot`;
    what is here is the tail those callers would otherwise each have to write
    -- stage the park, settle the sentence it owes against the thread, and say
    it once.

    Returns True if the spawn is allowed (and the budget was charged); False
    if the budget is out. On that branch the park is made DURABLE here, before
    a word of it is said: a notice on a thread that no pinned state backs is
    the worst of both endings -- nothing reconciles it, because nothing knows
    it is owed, and the window under it rolls over a day later with the issue
    running again beneath a comment saying it had stopped. The caller's own
    write follows and carries whatever the delivery settled.

    A park already standing for an exhausted budget is re-taken silently: the
    budget is re-decided on every eligible tick, so announcing it again would
    say the same sentence to the same thread once a poll until a human
    arrived. The thread is asked before anything is said, so a comment that
    landed under a write that failed is recorded as said rather than repeated
    -- and a thread this tick could not read is said nothing to at all, since
    the sentence it may already carry is exactly the one about to go out.
    The park stands and the notice stays owed, so the next tick reads again.

    `stage` is required rather than defaulted. It is what the park is
    attributed to and what the notice quotes, the budget is shared, and a
    default here would be one stage's name answering for another's spawn.

    `guard` is for a caller that may park only over what it read
    (`ParkGuard`): its writer takes the durable half, a park that does not
    land is said nothing and its thread is not read, and the notice is posted
    only where the guard, asked right before the post, says the park still
    stands -- otherwise it stays owed on the record for a later replay. None
    writes the park whole and posts as every other caller's park does.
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
    """Say what a standing retry-cap park is for, if nothing ever did (`park_notices.replay`).

    The entry the stages this budget gates call at the top of their tick,
    ahead of every gate a park routes past: those stages route an
    awaiting-human issue to a resume or to nothing, and neither road passes
    the gate that took the park, so a sentence left owed there would be owed
    for as long as the issue is parked.
    """
    return _park_notices.replay(gh, issue, state, _retry_park_state.RETRY_CAP_PARK)


def _grant_continuation(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Clear a standing retry-cap park and buy it one more attempt.

    The renewal the park's own notice asks for, and the only one there is: the
    window reopens HERE, at a human's word, and what it holds is a single
    slot. A whole fresh day would let one reply spend the cap over again with
    nobody watching, which is the runaway the budget exists to bound; one
    attempt makes every retry past the cap a decision somebody took.

    What it grants is written down as a count of attempts rather than as a
    counter to compare against the setting later. The setting is a global an
    operator moves while issues are in flight, and a grant expressed against
    it is worth whatever it has become by the time the spawn is asked for:
    nothing at all once the budget is turned off, and several attempts once it
    is widened. One is one, so it is stored as one -- and from here to the
    spawn that spends it, nothing this issue is answered with reads the cap.

    Whether the caller is entitled to grant it -- that a park stands, and that
    the comment asking is a trusted `/orchestrator continue` -- is the
    caller's to establish. What is here is what granting one does.
    """
    _retry_park_state.RETRY_CAP_PARK.emit(gh, issue, state, _retry_values.RetryCapPhase.CONTINUED)
    state.set(_retry_values.RETRY_CAP_CONTINUED, _retry_values._GRANTED_ATTEMPTS)
    state.set(_retry_values._RETRY_WINDOW_START, _usage._now_iso())
    state.set(_retry_values._RETRY_COUNT, 0)
    state.set(_retry_values._AWAITING_HUMAN, False)
    state.set(_retry_values._PARK_REASON, None)
    state.state_data.pop(_retry_values.RETRY_CAP_STAGE, None)
    _retry_park_state.RETRY_CAP_PARK.settle(state)
