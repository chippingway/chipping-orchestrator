# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The hold a standing retry-cap park takes on a stage's tick, and what lifts it.

Three roads meet a spent spawn budget's park -- an initial decomposition, a
developer tick, and a late adjudication -- and each asks it the same ladder:
whether the issue stands on its budget, whether the thread has been told what
for, and whether a trusted `/orchestrator continue` past that question buys
one more attempt. The ladder and its order are here. What a stage answers it
with rides on `RetryHold`: which replies count as an answer, what a grant
retires beside the park, and how the result is persisted. The reply filters
stay the stages' own, since what each park had already read before it asked
its question is a question about that stage's reply boundary.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    messages as _messages,
    park_notices as _park_notices,
    retry_budget as _retry_budget,
    retry_park_state as _retry_park_state,
    retry_values as _retry_values,
)

log = logging.getLogger("orchestrator.workflow")


def _owes_nothing() -> bool:
    """No sentence is owed beside the shared park's own."""
    return False


@dataclass(frozen=True)
class RetryHold:
    """What one stage answers the shared retry-cap hold with.

    `replies` reads the thread once and returns the trusted comments that can
    answer this park, beside whatever else the stage cut from that same read
    for its grant to spend -- so the words a grant records are the ones the
    command was found among. The stage guards its own read with
    `read_or_hold`, around exactly the calls it counts as the read, so a
    thread that cannot be read holds the park while a failure past that read
    is the tick's to raise. `retire` is handed both back once a trusted
    `/orchestrator continue` is among the replies, and clears in memory what
    the grant retires beside the park, ahead of the shared grant. `persist`
    writes the result once, so the retirement and the grant land in one write
    rather than two.

    `role` names the attempt a grant buys and `holding` what a standing park
    holds, in the log lines each stage has always written. `owes` answers
    whether the stage's own park owner still owes the thread a sentence beside
    the shared `retry_cap_notice`.
    """

    role: str
    replies: Callable[[], tuple[list, object]]
    retire: Callable[[list, object], None]
    persist: Callable[[], None]
    holding: str = "it"
    owes: Callable[[], bool] = _owes_nothing


def park_owns_the_tick(
    gh: GitHubClient, issue: Issue, state: PinnedState, hold: RetryHold,
) -> bool:
    """Whether a standing retry-cap park stops this tick where it is.

    True is the whole tick: the caller returns, having run none of the steps
    that would walk past this park. False means either that this issue is not
    parked on its budget at all, or that a human has just bought it another
    attempt -- and on that second answer the grant is already durable, so the
    fresh spawn below spends something the next tick would find again if this
    one dies before reaching it.

    A park that still owes the thread its sentence is held before anything on
    the thread is read as an answer. Saying the sentence moves the response
    boundary past everything written under the old one, so while the
    obligation stands a command on the thread is one written before the
    question was asked. What says it leaves the obligation standing for exactly
    one reason, an unreadable thread, and a second read taken here is as likely
    to succeed as the first was to fail: read clean, it would buy an attempt
    with words nobody wrote in reply and clear the notice they were owed on the
    way out. So the sentence goes first, and the tick after it is the one that
    can be answered.

    The refusal is recorded either way, because a park nobody can see going on
    refusing is one an operator reads as a workflow that stopped for no reason.
    """
    if not _park_notices.stands(state, _retry_park_state.RETRY_CAP_PARK):
        return False
    if _park_is_explained(issue, state, hold):
        if _continuation_is_bought(gh, issue, state, hold):
            hold.persist()
            return False
        log.info(
            "issue=#%d stands on a spent spawn budget; holding %s until a "
            "trusted /orchestrator continue buys another attempt",
            issue.number, hold.holding,
        )
    _retry_park_state.RETRY_CAP_PARK.emit(
        gh, issue, state, _retry_values.RetryCapPhase.STANDING,
    )
    return True


def _park_is_explained(
    issue: Issue, state: PinnedState, hold: RetryHold,
) -> bool:
    """Whether the thread has been told what this park is for.

    Asked before the thread is read for an answer, because an unsaid sentence
    means the question has not been put yet -- and what the delivery does when
    it finally lands is move the response boundary past every comment written
    under the old one. Read for a command first, the same words would buy an
    attempt and then be consumed by the notice explaining why the issue had
    stopped.
    """
    if _retry_park_state._owed_notice(state) is None and not hold.owes():
        return True
    log.info(
        "issue=#%d has still to be told what its retry-cap park is for; "
        "holding it rather than reading a command written before the "
        "question as an answer to it",
        issue.number,
    )
    return False


def _continuation_is_bought(
    gh: GitHubClient, issue: Issue, state: PinnedState, hold: RetryHold,
) -> bool:
    """Renew the budget if the thread carries the command that renews it.

    The command is looked for across the whole batch the stage counts, and the
    comment carrying it may carry words too: a decision that arrives with an
    explanation is still the decision. What the stage retires goes first, then
    the shared grant (`retry_budget._grant_continuation`).

    Mutates in memory only. The caller persists, through the stage's own
    write.
    """
    answered, reading = hold.replies()
    if not _messages._parse_orchestrator_continue(answered):
        return False
    log.info(
        "issue=#%d was continued by a trusted operator command; granting one "
        "more %s attempt", issue.number, hold.role,
    )
    hold.retire(answered, reading)
    _retry_budget._grant_continuation(gh, issue, state)
    return True


def read_or_hold[ReadT](issue: Issue, read: Callable[[], ReadT]) -> ReadT | None:
    """What a stage's thread read returns, or None when it cannot be taken.

    A read that could not be taken answers nothing said, which holds the park
    for the tick. The two failures are not symmetric: a park held one poll too
    long is answered by the next read, while a grant handed out on a thread
    nobody could read would spend an attempt no human asked for.
    """
    try:
        return read()
    except Exception:
        log.exception(
            "issue=#%d could not be read for the command that lifts a "
            "retry-cap park; holding the park this tick",
            issue.number,
        )
        return None
