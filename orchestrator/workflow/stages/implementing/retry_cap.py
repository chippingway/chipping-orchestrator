# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""This stage's answers to the hold a spent spawn budget takes on it.

The hold itself is the engine's (`retry_hold`). Here are the replies that count
as an answer, the watermark and session a grant retires, and the write they go
out in. What the park stops, and what the one command that lifts it buys, are
in `docs/state-machine.md#pinned-state` ("The retry budget").
"""
from __future__ import annotations

from functools import partial

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import retry_hold as _retry_hold
from orchestrator.workflow.stages.implementing import (
    session as _session,
)


def _park_owns_the_tick(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a standing retry-cap park stops this tick where it is.

    The shared hold's question (`retry_hold.park_owns_the_tick`), asked with
    this stage's answers.
    """
    return _retry_hold.park_owns_the_tick(gh, issue, state, _retry_hold.RetryHold(
        role="implementer",
        replies=partial(_trusted_replies, gh, issue, state),
        retire=partial(_retire_with_the_park, state),
        persist=partial(gh.write_pinned_state, issue, state),
    ))


def _retire_with_the_park(
    state: PinnedState, answered: list, reading: object,
) -> None:
    """Stage the batch a grant was bought with as consumed, and retire the session.

    The whole batch goes, up to the last TRUSTED comment, so an outsider's
    above it stays unread. The dev session goes with the park. Mutates in
    memory only.
    """
    state.set(
        _pinned_keys.LAST_ACTION_COMMENT_ID,
        max(reply.id for reply in answered),
    )
    _session._drop_poisoned_dev_session(state)


def _trusted_replies(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> tuple[list, None]:
    """The trusted comments past `last_action_comment_id`; none where the thread cannot be read."""
    thread = _retry_hold.read_or_hold(issue, partial(
        gh.comments_after, issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
    ))
    if thread is None:
        return [], None
    return filter_trusted(thread), None
