# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The park reasons, pinned-state keys, and run identity the owners share.

The reasons share the `discussion_` prefix, because that prefix is what a park of
this stage is recognized by, here and outside the package. What each key records,
and which writes set and retire it, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`") and `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys

_DISCUSSION_STAGE = "discussion"

_DECOMPOSER_ROLE = "decomposer"

_ROUTE_DISCUSSION_ROUND = "discussion_round"

_ROUTE_DISCUSSION_RESUME = "discussion_resume"

_PLAN_PATH = "discussion_plan_path"

_PLAN_SHA = "discussion_plan_sha"

_PUBLISHING_SHA = "discussion_publishing_sha"

_DISCUSSION_AGENT_KEY = "discussion_agent"

_DISCUSSION_SESSION_KEY = "discussion_session_id"

_ROUND_BRANCH = "discussion_round_branch"

_ROUND_SHA = "discussion_round_sha"

_ROUND_OPEN = "discussion_round_open"

_BASE_SHA = "discussion_base_sha"

_LAST_DISCUSSION_AT = "last_discussion_at"

_DISCUSSION_PARK_PREFIX = "discussion_"

_DISCUSSION_RESPONSE = "discussion_response"

_DISCUSSION_COMMITS = "discussion_commits"

_DISCUSSION_DIRTY = "discussion_dirty"

_DISCUSSION_SILENT = "discussion_silent"

_DISCUSSION_STRANDED = "discussion_stranded"

_DISCUSSION_UNREADABLE = "discussion_unreadable_worktree"

_DISCUSSION_TIMEOUT = "discussion_timeout"

_DISCUSSION_PLAN_PUBLISHED = "discussion_plan_published"

_DISCUSSION_PLAN_INVALID = "discussion_plan_invalid"

_DISCUSSION_PUSH_FAILED = "discussion_push_failed"

_DISCUSSION_PUBLISHING = "discussion_publishing"

_DISCUSSION_STALE_PUBLISH = "discussion_stale_publication"

_DISCUSSION_PLAN_UNATTRIBUTED = "discussion_plan_unattributed"

# The parks whose comment names a checkout to repair -- with the command to
# repair it with, where there is one to give. The timeout park is deliberately
# absent: it tells an operator to inspect the worktree without claiming anything
# is wrong with it. The failed push is present although its commit is a valid
# plan: its comment quotes the reset that drops the plan.
_REPAIR_PARK_REASONS = frozenset((
    _DISCUSSION_COMMITS,
    _DISCUSSION_DIRTY,
    _DISCUSSION_PLAN_INVALID,
    _DISCUSSION_PLAN_UNATTRIBUTED,
    _DISCUSSION_PUSH_FAILED,
    _DISCUSSION_STALE_PUBLISH,
    _DISCUSSION_STRANDED,
    _DISCUSSION_UNREADABLE,
))


def _parked_by_discussion(state: PinnedState) -> bool:
    """True when the issue awaits a human under a `discussion_` park reason."""
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    park_reason = state.get(_pinned_keys.PARK_REASON)
    return str(park_reason or "").startswith(_DISCUSSION_PARK_PREFIX)


def _repair_already_requested(state: PinnedState) -> bool:
    """True when the park on this issue already said how to fix the checkout."""
    return str(state.get(_pinned_keys.PARK_REASON) or "") in _REPAIR_PARK_REASONS


def _round_in_flight(state: PinnedState) -> bool:
    """True when a round of this stage opened and has not reported yet."""
    return bool(state.get(_ROUND_OPEN))


def _plan_path(issue_number: int) -> str:
    """The one path a discussion round is allowed to commit, for one issue.

    Named after the issue rather than after the branch or the round, so a
    second discussion on the same issue rewrites the same file and the diff
    against base stays one path -- and so an operator reading the repository
    finds the plan by the issue number they already have.
    """
    return f"plans/issue-{issue_number}.md"


def _plan_published(state: PinnedState) -> bool:
    """True when the plan path and a pull request number are both on record."""
    planned = bool(state.get(_PLAN_PATH))
    return planned and state.get(_pinned_keys.PR_NUMBER) is not None
