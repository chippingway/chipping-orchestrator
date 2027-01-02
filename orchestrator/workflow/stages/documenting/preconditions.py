# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What has to be settled before a docs agent may spawn.

What each guard here answers, and where each stands in the tick's order, is in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    messages as _messages,
    park_watermarks as _park_watermarks,
    terminals as _terminals,
)
from orchestrator.workflow.stages.documenting import (
    final_completion as _final_completion,
    parks as _parks,
    state as _state,
)


def _documenting_parked_no_input(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Already-parked, no-new-input fast path.

    Returns True when the issue is parked with nothing to act on (the
    caller must return), False to proceed with the normal docs flow.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    # A reply to one of these is the base refresh's to consume
    # (`docs/state-machine.md#base-refresh`).
    if state.get(_pinned_keys.PARK_REASON) in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return True
    last_action_id = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    return not filter_trusted(gh.comments_after(issue, last_action_id))


def _refuse_parked_continue_command(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Refuse a content-free `/orchestrator continue` on a `documenting` park
    that needs real human guidance, BEFORE the drift / resume paths.

    Returns True when one was refused (command consumed, note posted) and the
    caller must return; writes pinned state. Returns False to fall through: not
    parked, an auto-rebase park (the refresh loop owns the nudge), no new
    comment, no bare continue, a park a bare continue retries, or a command
    posted alongside genuine guidance.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    park_reason = state.get(_pinned_keys.PARK_REASON)
    if park_reason in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return False
    new_comments = filter_trusted(
        gh.comments_after(issue, _parks._asked_since(state))
    )
    if not new_comments:
        return False
    action = _messages._continue_command_action(new_comments, park_reason)
    # A docs commit its own run did not pass on is answered by the docs pass
    # the continue resumes, so the command is retried there, not refused.
    if action != "refuse" or _final_completion._reruns_the_pass(state):
        return False
    boundary = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    _park_watermarks._refuse_parked_continue(gh, issue, state, new_comments)
    if state.get(_state._UNWIND_PENDING):
        _parks._holds_the_reply_boundary(state, boundary)
    gh.write_pinned_state(issue, state)
    return True


def _documenting_preconditions_handled(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    pr_number,
) -> bool:
    """Run the pre-context guards; True when the tick is already resolved."""
    if _terminals._terminal_stops_the_tick(gh, spec, issue, state):
        return True
    if pr_number is None:
        _parks._park_documenting_without_pr(gh, issue, state)
        return True
    return _refuse_parked_continue_command(gh, issue, state)
