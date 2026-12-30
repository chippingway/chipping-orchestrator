# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The durable daily-retry park and the sentence its thread is still owed.

`RETRY_CAP_PARK` declares this park to the shared notice protocol
(`park_notices.py`). The pinned fields, and why the park keeps a stage of its
own, are in `docs/state-machine.md#pinned-state` ("The retry budget")."""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import retry_values as _retry_values
from orchestrator.workflow.engine.park_notice_values import ParkSpec


def _park_stage(state: PinnedState) -> str | None:
    """Which stage's spawn the standing park ran out of, or None where it names no readable one."""
    stage = state.get(_retry_values.RETRY_CAP_STAGE)
    return stage if isinstance(stage, str) and stage else None


def _owed_notice(state: PinnedState) -> str | None:
    """The sentence this park has still to say; anything but a non-empty string reads as nothing owed."""
    owed = state.get(_retry_values.RETRY_CAP_NOTICE)
    return owed if isinstance(owed, str) and owed else None


def _audit_stage(gh: GitHubClient, issue: Issue, state: PinnedState) -> str | None:
    """The stage a retry-cap audit record names: the park's own, not the label's."""
    return _park_stage(state)


def _cap_message(decision: _retry_values.RetryDecision) -> str:
    """What the park explains to the humans it stops the issue for.

    When the window opened is quoted because an operator needs it to tell a
    budget that is genuinely spent from a counter something left behind.
    """
    return (
        f"hit retry cap ({decision.cap}/day) for {decision.stage}; "
        f"manual intervention needed. "
        f"Window opened at {decision.window_start}."
    )


# Unbounded outside a bounded-park scope (`park_watermarks.bounded_parks`);
# which way a repair moves the watermark is on `park_notices._repair_watermark`.
RETRY_CAP_PARK = ParkSpec(
    reason=_retry_values.PARK_RETRY_CAP,
    notice_key=_retry_values.RETRY_CAP_NOTICE,
    event=_retry_values._RETRY_CAP_EVENT,
    label="retry-cap",
    bounded=False,
    message=_owed_notice,
    stage=_audit_stage,
    phases=_retry_values.RetryCapPhase,
)
