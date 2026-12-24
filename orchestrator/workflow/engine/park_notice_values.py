# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a park owing its thread a notice declares, and what reading the thread can answer.

Two parks owe their thread a sentence once they stand: the one a spent
lifetime ledger takes and the one an exhausted daily retry budget takes. They
keep one protocol (`park_notices.py`), and `ParkSpec` is everything they differ
by. Each declares its spec beside its own state
(`run_limit_state.RUN_LIMIT_PARK`, `retry_park_state.RETRY_CAP_PARK`), so this
vocabulary loads neither park."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState

_AWAITING_HUMAN = "awaiting_human"

_PARK_REASON = "park_reason"

# The consumed-comment watermark, and the floor an undelivered notice is looked
# for above. An unbounded delivery whose post came back with an id ratchets it
# to the notice, so a sentence whose write failed sits ABOVE the mark its post
# should have moved. Even a completed delivery can leave its notice above the
# mark: an unbounded post that returned no id leaves the mark where it was,
# and a bounded delivery walks it only through our own identified comments, so
# it stops below a reply nobody read.
_LAST_ACTION_COMMENT_ID = "last_action_comment_id"

# What a thread read answers when the request itself failed. A sentinel rather
# than None, because None is the answer for a thread that was read and does
# not carry the notice -- and only that one may be posted over.
_UNREADABLE_THREAD = object()


class NoticeReading(StrEnum):
    """What a thread was found to say about a notice a park still owes.

    Three answers rather than two, because the two ways of not finding it are
    not the same thing. A thread that does not carry the sentence is owed it.
    A thread nobody could read says nothing at all -- and the sentence may
    already be on it, posted by a tick whose pinned write then failed, which
    is the exact state this reconciliation exists for. Read as a miss, a
    request that failed would post the duplicate the protocol is here to
    stop, so it is its own answer and the delivery stands down for the tick.
    """

    SAID = "said"
    UNSAID = "unsaid"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class ParkSpec:
    """One park that owes its thread a notice, as the shared protocol reads it.

    `reason` is the durable `park_reason` the park stands under, and
    `notice_key` the pinned field its owed notice is held in. `message` reads
    the sentence still owed off that field, or None for nothing owed, and it is
    where the two notices' shapes differ: the run-limit notice is a record
    carrying the reading it explains, the retry-cap notice the bare sentence.
    `label` names the park in the protocol's log lines.

    `event` is the audit stream the park's phases are recorded on, `stage`
    reads the stage each record names, and `phases` is the park's own phase
    vocabulary, whose `DELIVERED` and `RECONCILED` the protocol records.

    `bounded` says the park's delivery records the thread read only through
    our own identified comments (`guards._park_awaiting_human`), and its
    repair of a lost write walks the same way. An unbounded park is bounded
    only inside a `park_watermarks.bounded_parks` scope; outside one its
    repair ratchets the watermark straight to the notice.
    """

    reason: str
    notice_key: str
    event: str
    label: str
    bounded: bool
    message: Callable[[PinnedState], str | None]
    stage: Callable[[GitHubClient, Issue, PinnedState], str | None]
    phases: type[StrEnum]

    def settle(self, state: PinnedState) -> None:
        """Drop the obligation, however it ended.

        One name for every ending, because the field records an obligation
        rather than an event: a sentence posted to the thread and one a park
        retired before anybody read it leave exactly nothing owed.
        """
        state.state_data.pop(self.notice_key, None)

    def emit(self, gh: GitHubClient, issue: Issue, state: PinnedState, phase: StrEnum) -> None:
        """Record which step of this park one tick took, on the park's own stream."""
        gh.emit_event(
            self.event,
            issue_number=issue.number,
            stage=self.stage(gh, issue, state),
            phase=phase,
        )
