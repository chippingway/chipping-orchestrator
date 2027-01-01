# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one funnel every park of this stage goes through.

The reason is made the durable one here rather than at each ending, since a park
recorded without it would read on the next tick as one some other stage wrote,
and earn a second round over the top of the first. When a park is taken, and
what its event carries, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from typing import Any

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.discussion import models as _models, state as _state


def _park_discussion(
    run: _models._DiscussionRun, message: str, *, reason: str,
) -> None:
    """Post `message`, stage the park under `reason`, and write everything staged so far.

    `last_action_comment_id` is put back to the value this call was entered with,
    so a comment posted while the agent ran stays unread.
    """
    consumed_through = run.state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    _guards._park_awaiting_human(
        run.gh, run.issue, run.state, message,
        reason=reason,
        keep_reason=True,
        **_discussion_correlation(run),
    )
    run.state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, consumed_through)
    # A park IS the report a round owes: a flag left standing would have a
    # later tick attribute somebody else's commit to a round already answered. The
    # anchor stays: what it still answers for is in
    # `docs/state-machine.md#pinned-state` ("Crash-recovery anchors").
    run.state.set(_state._ROUND_OPEN, None)
    run.gh.write_pinned_state(run.issue, run.state)


def _discussion_correlation(run: _models._DiscussionRun) -> dict[str, Any]:
    """The bounded identifiers a discussion park reports beside its reason."""
    return _guards._screened_correlation({
        "route": run.route,
        "agent_role": _state._DECOMPOSER_ROLE,
        "session_id": run.state.get(_state._DISCUSSION_SESSION_KEY) or None,
        "pr_number": _plan_pr_number(run.state),
        "sha": _artifact_sha(run.state),
    })


def _plan_pr_number(state: PinnedState) -> int | None:
    """The recorded plan's pull request number, or None where no plan is on record."""
    if not _state._plan_published(state):
        return None
    return _guards._safe_int(state.get(_pinned_keys.PR_NUMBER))


def _artifact_sha(state: PinnedState) -> str | None:
    """The commit a publication is in flight on, else the last recorded plan's, else None."""
    return (
        state.get(_state._PUBLISHING_SHA)
        or state.get(_state._PLAN_SHA)
        or None
    )
