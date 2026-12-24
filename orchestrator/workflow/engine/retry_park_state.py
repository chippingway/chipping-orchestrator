# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The durable daily-retry park and the sentence its thread is still owed.

Reading and settling an obligation changes no launch count. The park keeps
its own stage so a later tick can reconcile the notice without running a stage.

`RETRY_CAP_PARK` declares this park to the shared notice protocol
(`park_notices.py`), which reads the bare sentence through `_owed_notice` and
reports each phase under the park's own stage."""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import retry_values as _retry_values
from orchestrator.workflow.engine.park_notice_values import ParkSpec


def _park_stage(state: PinnedState) -> str | None:
    """Which stage's fresh spawn the standing park ran out of, if it says.

    An issue parked before this field existed, or hand-edited out of it,
    answers None -- the audit record drops the stage rather than reporting a
    guessed one, and the next refusal writes its own.
    """
    stage = state.get(_retry_values.RETRY_CAP_STAGE)
    return stage if isinstance(stage, str) and stage else None


def _owed_notice(state: PinnedState) -> str | None:
    """The sentence this park has still to say, if it has one.

    Anything but a non-empty string reads as nothing owed: an issue recorded
    before this field existed, and a hand-edited one, both leave a park that
    says nothing rather than a tick that raises over the shape of a note.
    """
    owed = state.get(_retry_values.RETRY_CAP_NOTICE)
    return owed if isinstance(owed, str) and owed else None


def _audit_stage(gh: GitHubClient, issue: Issue, state: PinnedState) -> str | None:
    """The stage a retry-cap audit record names: the park's own, not the label's.

    The budget is shared, and the label an issue wears while parked is not
    always the stage whose spawn ran out. A park carrying no readable stage
    reports none at all, which the record builder drops -- a phase with no
    stage is still countable, and a guessed one is worse than a missing one.
    """
    return _park_stage(state)


def _cap_message(decision: _retry_values.RetryDecision) -> str:
    """What the park explains to the humans it stops the issue for.

    The window it opened at is quoted because that is the fact the refusal was
    made on, and the one an operator needs to tell a budget that is genuinely
    spent from a counter something left behind.
    """
    return (
        f"hit retry cap ({decision.cap}/day) for {decision.stage}; "
        f"manual intervention needed. "
        f"Window opened at {decision.window_start}."
    )


# Unbounded: its delivery moves the watermark to the notice where the post
# comes back with an id, and the repair of a lost write behind it ratchets the
# watermark to the notice found on the thread. Either one run inside a
# bounded-park scope (`park_watermarks.bounded_parks`) walks instead, through
# our own identified comments and no further. A repair asks the scope it runs
# in, not the one the lost delivery ran under, so an initial decomposition's
# stage-entry replay walks even after a delivery that ratcheted, and stops
# below the notice wherever a reply nobody read sits between.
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
