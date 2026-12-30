# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a park owing its thread a notice declares, and what reading the thread can answer.

`ParkSpec` is everything the parks that keep the one protocol (`park_notices.py`)
differ by. Each declares its spec beside its own state, so this
vocabulary loads no park."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState

# What a thread read answers when the request itself failed. A sentinel rather
# than None, because None is the answer for a thread that was read and does
# not carry the notice -- and only that one may be posted over.
_UNREADABLE_THREAD = object()


class NoticeReading(StrEnum):
    """What a thread was found to say about a notice a park still owes.

    Three answers rather than two: a thread nobody could read is neither one
    that carries the sentence nor one owed it, for the reason in
    `docs/state-machine.md#pinned-state` ("The retry budget").
    """

    SAID = "said"
    UNSAID = "unsaid"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class ParkSpec:
    """One park that owes its thread a notice, as the shared protocol reads it.

    `reason` is the durable `park_reason` the park stands under, and
    `notice_key` the pinned field its owed notice is held in. `message` reads
    the sentence still owed off that field, or None for nothing owed.
    `label` names the park in the protocol's log lines.

    `event` is the audit stream the park's phases are recorded on, `stage`
    reads the stage each record names, and `phases` is the park's own phase
    vocabulary, whose `DELIVERED` and `RECONCILED` the protocol records.

    `bounded` says the park's delivery records the thread read only through
    our own identified comments (`guards._park_awaiting_human`), and its
    repair of a lost write walks the same way.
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
        """Drop the obligation, however it ended: said, or retired before anybody read it."""
        state.state_data.pop(self.notice_key, None)

    def emit(self, gh: GitHubClient, issue: Issue, state: PinnedState, phase: StrEnum) -> None:
        """Record which step of this park one tick took, on the park's own stream."""
        gh.emit_event(
            self.event,
            issue_number=issue.number,
            stage=self.stage(gh, issue, state),
            phase=phase,
        )
