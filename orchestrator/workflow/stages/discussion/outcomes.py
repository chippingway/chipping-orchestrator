# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a finished discussion round left behind, in the order that matters.

The outcome is selected before any of it is routed, so a park's message can be
reworded without touching the order the decisions are made in. That order, and
why each reading comes ahead of the next, is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.workflow.engine import guards as _guards, usage as _usage
from orchestrator.workflow.stages.discussion import (
    checkout_parks as _checkout_parks,
    models as _models,
    outcome_parks as _outcome_parks,
    publication as _publication,
    publication_parks as _publication_parks,
    state as _state,
)


def _round_committed(
    run: _models._DiscussionRun, round_result: _models._DiscussionRound,
) -> bool | None:
    """True when HEAD moved under this round, or None where either `HEAD` read failed."""
    worktree = _worktree_paths._worktree_path(run.spec, run.issue.number)
    head_after = _verification_probes._head_sha(worktree)
    if not head_after or not round_result.head_before:
        return None
    return head_after != round_result.head_before


def _declined_round(
    run: _models._DiscussionRun, discussion_result,
) -> bool:
    """Whether the round was never invoked, is unaccounted, or meets a live pause.

    An unaccounted one is declined because its state is withheld from the write
    a disposition lands with (`usage._run_agent_tracked`).
    """
    if _guards._ignore_if_never_invoked(run.issue, discussion_result):
        return True
    return discussion_result.unaccounted or _guards._paused_during_agent_run(run.gh, run.issue)


def _assess_discussion_outcome(
    run: _models._DiscussionRun, round_result: _models._DiscussionRound,
) -> _models._DiscussionOutcome:
    """Inspect a completed agent round in the stage's required order."""
    discussion_result = round_result.agent_result
    if _declined_round(run, discussion_result):
        return _models._DiscussionOutcome(None)

    run.state.set(_state._LAST_DISCUSSION_AT, _usage._now_iso())

    committed = _round_committed(run, round_result)
    if committed is None:
        return _models._DiscussionOutcome(_state._DISCUSSION_UNREADABLE)
    if committed:
        return _models._DiscussionOutcome(_state._DISCUSSION_COMMITS)

    if discussion_result.timed_out:
        return _models._DiscussionOutcome(_state._DISCUSSION_TIMEOUT)

    return _assess_discussion_worktree(run, round_result)


def _assess_discussion_worktree(
    run: _models._DiscussionRun, round_result: _models._DiscussionRound,
) -> _models._DiscussionOutcome:
    """Classify an unmoved-HEAD, non-timeout round by its tree, then interruption, then response."""
    discussion_result = round_result.agent_result
    worktree = _worktree_paths._worktree_path(run.spec, run.issue.number)
    dirty_files = tuple(
        _worktree_status._worktree_dirty_files(worktree),
    )
    if dirty_files:
        return _models._DiscussionOutcome(
            _state._DISCUSSION_DIRTY, dirty_files=dirty_files,
        )

    if _guards._ignore_if_interrupted(run.issue, discussion_result):
        return _models._DiscussionOutcome(None)

    response = (discussion_result.last_message or "").strip()
    if response:
        return _models._DiscussionOutcome(
            _state._DISCUSSION_RESPONSE, response=response,
        )
    return _models._DiscussionOutcome(_state._DISCUSSION_SILENT)


def _dispose_round_commit(run: _models._DiscussionRun) -> None:
    """Hand what the round committed to its publication, or refuse it in the round's name."""
    unpublishable = _publication._publish_plan_if_committed(run)
    if unpublishable is not None:
        _publication_parks._park_unpublishable_plan(run, unpublishable)


def _route_discussion_outcome(
    run: _models._DiscussionRun,
    round_result: _models._DiscussionRound,
    outcome: _models._DiscussionOutcome,
) -> None:
    """Route the outcome selected by `_assess_discussion_outcome` to its ending."""
    if outcome.park_reason == _state._DISCUSSION_UNREADABLE:
        _checkout_parks._park_unreadable_round(run)
        return
    if outcome.park_reason == _state._DISCUSSION_COMMITS:
        _dispose_round_commit(run)
        return
    if outcome.park_reason == _state._DISCUSSION_TIMEOUT:
        _outcome_parks._park_timed_out_discussion(run)
        return
    if outcome.park_reason == _state._DISCUSSION_DIRTY:
        _checkout_parks._park_dirty_discussion(run, outcome.dirty_files)
        return
    if outcome.park_reason == _state._DISCUSSION_SILENT:
        _outcome_parks._park_silent_discussion(run, round_result.agent_result)
        return
    _outcome_parks._park_discussion_response(run, outcome.response)
