# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Why a conversation stage's park is checked before an implementing relabel is trusted.

The `question` and `discussion` stages both park with `awaiting_human=True` and
a stage-prefixed reason so their own next tick can pick the conversation back
up. Implementing's resume path cannot read those flags, so a relabel out of
either stage clears them, is refused, or waits a tick, and what the issue still
carries decides a refusal (`relabel_hazard`), never the park reason alone.

Clearing them hands the developer nothing and records no delivery: only what the
implementer's bounded first prompt records as quoted of the conversation
counts as answered feedback (`thread_delivery`).

The screen is described in `docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.stages.discussion.state import (
    _PLAN_PATH,
    _PLAN_SHA,
    _PUBLISHING_SHA,
    _ROUND_BRANCH,
    _ROUND_OPEN,
    _ROUND_SHA,
)
from orchestrator.workflow.stages.implementing import (
    plan_reading as _plan_reading,
    relabel_hazard as _relabel_hazard,
    relabel_refusal as _relabel_refusal,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# The stages this guard answers for, by the prefix their park reasons carry.
_READ_ONLY_PARK_STAGES: tuple[str, ...] = (
    str(WorkflowLabel.QUESTION), str(WorkflowLabel.DISCUSSION),
)


def _parked_read_only_stage(state: PinnedState) -> str | None:
    """Return the conversation stage whose unfinished work this issue carries.

    The in-flight records are read ahead of the park, because an opening round
    leaves the issue unparked by design.
    """
    if _discussion_in_flight(state):
        return str(WorkflowLabel.DISCUSSION)
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return None
    park_reason = state.get(_pinned_keys.PARK_REASON)
    if not isinstance(park_reason, str):
        return None
    for stage in _READ_ONLY_PARK_STAGES:
        if park_reason.startswith(f"{stage}_"):
            return stage
    return None


def _discussion_in_flight(state: PinnedState) -> bool:
    """True while a discussion round or publication is unfinished here.

    Both records are written BEFORE the thing they describe, and neither
    depends on `awaiting_human`.
    """
    return bool(state.get(_ROUND_OPEN)) or bool(state.get(_PUBLISHING_SHA))


def _handle_stale_read_only_park(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """Clear a conversation stage's park a relabel left, or refuse the relabel.

    Returns True when the caller must return this tick: the unsafe relabel
    stands parked as `<stage>_unsafe_relabel`, and pinned state was written.

    It also returns True, writing nothing at all, when the plan PR this issue
    records could not be read, or when what it carries could not be put on the
    branch. What that PR is on decides both what the developer inherits and what
    the write below records in place of the path record it retires, and guessing
    either is worse than waiting: the next tick asks again from the same durable
    state.

    Returns False on no such park, or one this has cleared. A branch or checkout
    live work may not use raises `naming.BranchRefused` with the park standing.
    """
    stage = _parked_read_only_stage(state)
    if stage is None:
        return False
    reviewed = _plan_reading._reviewed_plan(gh, issue, state)
    if reviewed is None:
        return True
    hazard = _relabel_hazard._read_only_relabel_hazard(
        spec, issue, state, reviewed,
    )
    if hazard is not None:
        return _relabel_refusal._refuse_read_only_relabel(
            gh, issue, state, stage, hazard,
        )
    inherited = _plan_reading._inherited_tip(spec, issue, state, reviewed)
    if inherited.pending:
        return True
    _clear_stale_read_only_park(gh, issue, state, reviewed.head, inherited.sha)
    # Written HERE, before the caller reaches the spawn, because accepting the
    # handoff is a durable fact and not a staged one.
    gh.write_pinned_state(issue, state)
    return False


def _clear_stale_read_only_park(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    reviewed_sha: str,
    inherited_sha: str | None,
) -> None:
    state.clear_park()
    # Handed over, not dropped: the fresh spawn must not read this tip as a previous dev run's.
    state.set(_state._READ_ONLY_BASELINE_SHA, inherited_sha)
    state.set(_ROUND_BRANCH, None)
    state.set(_ROUND_SHA, None)
    _retire_plan_records(state, reviewed_sha)
    latest = gh.latest_comment_id(issue)
    if isinstance(latest, int):
        prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
        if not isinstance(prior, int) or latest > prior:
            state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, latest)


def _retire_plan_records(state: PinnedState, reviewed_sha: str) -> None:
    """Spend the `discussion` stage's records, and leave the plan's head behind.

    The head the PR is on NOW goes in beside the path record's retirement, in
    the caller's one write: with the path gone and the published commit still
    recorded, the humans' own amendment would read as an implementation.

    The two mid-flight records go with them: a round nobody finished is one the
    relabel has just answered another way, and a flag
    outliving it would have that stage claim a commit the dev made.
    """
    if reviewed_sha:
        state.set(_PLAN_SHA, reviewed_sha)
    state.set(_PLAN_PATH, None)
    state.set(_PUBLISHING_SHA, None)
    state.set(_ROUND_OPEN, None)
