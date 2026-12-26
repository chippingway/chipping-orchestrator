# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reserve human bare-continue replies for an active measurement park.

The current reason and wait must agree before a thread read can answer
this park. Mixed feedback stays with its stage; only a batch consisting
entirely of bare continue commands belongs to measurement recovery.

Which replies are a human's is `parked_replies`' one cut, the one the frozen
reply batch is cut by. Read any wider here and this park's own notice --
posted above a command a human wrote while the agent was out -- makes the
batch look mixed, so the retry never fires and the resume spends the command.
Why the reservation defers the whole tick is in
`docs/state-machine.md#pinned-state` ("HITL park").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github import (
    client as _client,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.engine import messages as _messages
from orchestrator.workflow.stages.implementing import (
    late_measurement_state as _late_measurement_state,
    parked_replies as _parked_replies,
    state as _state,
)


def _answers_the_measurement_park(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState,
) -> list:
    """The bare continues a human has written on a measurement park, if any.

    Empty for everything else, and each exclusion is its own answer. An issue
    parked for another reason is not this park's to retry; a thread with
    nothing new on it is a human who has not replied yet; and a reply carrying
    real words is guidance, which belongs to the ordinary resume that feeds it
    to the developer rather than to a reading taken behind their back.
    """
    if state.get(_state._PARK_REASON) != _late_measurement_state.PARK_MEASUREMENT_FAILED:
        return []
    if not state.get(_state._AWAITING_HUMAN):
        return []
    replies = _parked_replies._fresh_replies(gh, issue, state)
    return replies if _reserved_for_the_measurement_park(replies, state) else []


def _reserved_for_the_measurement_park(replies: list, state) -> bool:
    """Whether this batch is one only this park's own road may consume.

    ALL of them, which is this park's own rule rather than the last-reply one
    the authorization command is read by. A reading is retried by a reply that
    asks for nothing else; a batch carrying real words is guidance, and the
    ordinary resume feeding it to the developer is exactly what it is owed.
    """
    if state.get(_state._PARK_REASON) != _late_measurement_state.PARK_MEASUREMENT_FAILED:
        return False
    if not state.get(_state._AWAITING_HUMAN):
        return False
    if not _messages._parse_orchestrator_continue(replies):
        return False
    return all(
        _messages._is_bare_orchestrator_continue(reply) for reply in replies
    )
