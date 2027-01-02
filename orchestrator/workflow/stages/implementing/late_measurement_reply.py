# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read the human bare-continue replies that answer an active measurement park.

The current reason and wait must agree before a thread read can answer
this park. Which batch belongs to measurement recovery rather than to the
stage is `reserved_replies`' to say.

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
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import parked_replies as _parked_replies, reserved_replies as _reserved_replies


def _answers_the_measurement_park(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState,
) -> list:
    """The bare continues a human has written on a measurement park, if any.

    Empty for an issue not parked on a measurement, a thread with nothing new
    on it, and a batch `_reserved_for_the_measurement_park` does not reserve.
    """
    if state.get(_pinned_keys.PARK_REASON) != _reserved_replies.PARK_MEASUREMENT_FAILED:
        return []
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return []
    replies = _parked_replies._fresh_replies(gh, issue, state)
    return replies if _reserved_replies._reserved_for_the_measurement_park(replies, state) else []
