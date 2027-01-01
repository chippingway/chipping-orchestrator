# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One `discussion` tick, in the order its questions have to be asked.

Whether the conversation is over comes first, then a publication that started
and did not finish (one parked as a failed push waits for its reply), then whose
turn it is, then what the checkout holds, and only then a round. Why each comes
ahead of the next is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.stages.discussion import (
    checkout_parks as _checkout_parks,
    outcomes as _outcomes,
    recovery as _recovery,
    run as _run,
    session as _session,
    settlement as _settlement,
    state as _state,
    terminal as _terminal,
)
from orchestrator.workflow.stages.discussion.models import _DiscussionRun


def _run_discussion_round(
    run: _DiscussionRun, replies: list | None = None,
) -> None:
    """Open one round and route the outcome it earned, if it earned one."""
    round_result = _run._open_discussion_round(run, replies)
    outcome = _outcomes._assess_discussion_outcome(run, round_result)
    if outcome.park_reason is not None:
        _outcomes._route_discussion_outcome(run, round_result, outcome)


def _resume_parked_discussion(run: _DiscussionRun) -> None:
    """Open a round on the humans' reply to the park, if there is one and nothing holds it."""
    new_replies = _session._new_trusted_replies(run)
    if not new_replies:
        return
    if _hold_resume_for_repair(run, new_replies):
        return
    _run_discussion_round(run, new_replies)


def _hold_resume_for_repair(
    run: _DiscussionRun, replies: list,
) -> bool:
    """True when this tick may open no round on the replies.

    A publication in flight is asked about first, then a tip off the round's
    anchor, then a dirty or unreadable tree, which is reported unless the
    standing park already asked for a repair.
    """
    already_asked = _state._repair_already_requested(run.state)
    if _recovery._settle_pending_publication(run, tuple(replies)):
        return True
    checkout = _settlement._checkout_reading(run)
    if checkout.moved:
        _settlement._settle_commit_under_park(
            run, already_asked=already_asked,
        )
        return True
    if checkout.state.readable and not checkout.state.paths:
        return False
    if not already_asked:
        _checkout_parks._park_blocked_resume(run, checkout.state)
    return True


def _handle_discussion(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
) -> None:
    """Take one tick of the `discussion` stage for `issue`."""
    discussion_run = _DiscussionRun.start(gh, spec, issue)
    if _terminal._drain_discussion_terminals(discussion_run):
        return
    if _recovery._finish_interrupted_publication(discussion_run):
        return
    if discussion_run.route == _state._ROUTE_DISCUSSION_RESUME:
        _resume_parked_discussion(discussion_run)
        return
    checkout = _settlement._checkout_reading(discussion_run)
    if checkout.moved:
        _settlement._settle_moved_checkout(discussion_run)
        return
    if not checkout.state.readable or checkout.state.paths:
        _checkout_parks._park_stranded_worktree(discussion_run, checkout.state)
        return
    _run_discussion_round(discussion_run)
