# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hold exhausted agent-run work while admitting grants and terminal cleanup.

Why the hold sits ahead of every stage, what steps past it, and what lifts it
are in `docs/state-machine.md#per-tick-flow-workflowengineticktick` ("The
agent-run-limit hold").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import (
    _ISSUE_STATE_CLOSED,
    issue_is_closed,
)
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    park_notices as _park_notices,
    run_grant as _run_grant,
    run_limit_state as _run_limit_state,
    run_limit_values as _run_limit_values,
    terminal_reading as _terminal_reading,
)
from orchestrator.workflow.stages.implementing import handler as _implementing_handler
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


# What a pull request reads as once it is over, whichever way it ended. The
# run-limit hold asks for both together, because what it is deciding is
# whether the work is finished rather than which ending finished it.
_ENDED_PR_STATES = frozenset((_terminal_reading._MERGED, _ISSUE_STATE_CLOSED))


def _run_limit_holds_the_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    ended: bool,
) -> bool:
    """Whether a standing agent-run-limit park stops this tick.

    True is the whole tick: no handler is called. False means the park does not
    stand, that `ended` says the work is already over (`_spent_work_has_ended`),
    or that a trusted command has just lifted the park
    (`run_grant._lifts_the_park`) -- asked behind the ending.

    On a tick it holds, the sentence the park owes the thread is replayed
    first, and the `standing` phase is recorded once the replay returns,
    whether or not it said anything.
    """
    if not _park_notices.stands(state, _run_limit_state.RUN_LIMIT_PARK) or ended:
        return False
    if _run_grant._lifts_the_park(gh, issue, state):
        return False
    log.info(
        "repo=%s issue=#%s has spent every agent run it is allowed; holding "
        "it for a human rather than dispatching it",
        spec.slug, issue.number,
    )
    _park_notices.replay(gh, issue, state, _run_limit_state.RUN_LIMIT_PARK)
    _run_limit_state.RUN_LIMIT_PARK.emit(
        gh, issue, state, _run_limit_values.RunLimitPhase.STANDING,
    )
    return True


def _spent_work_has_ended(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    label: str | None,
    observed_closed: bool,
) -> bool:
    """Whether the work a spent ledger would hold is already over.

    Asked BEHIND the park, and that is what keeps it cheap: the pull-request
    half below is a request, and an issue not standing on that park has no hold
    for an ending to lift. A closed ISSUE answers first, off the object in hand
    or the poll's own reading.
    """
    if not _park_notices.stands(state, _run_limit_state.RUN_LIMIT_PARK):
        return False
    if observed_closed or issue_is_closed(issue):
        return True
    return _recorded_pr_has_ended(gh, issue, state, label)


def _recorded_pr_has_ended(
    gh: GitHubClient, issue: Issue, state: PinnedState, label: str | None,
) -> bool:
    """Whether the pull request this issue records has merged or been closed.

    A reading that did not come back answers False and leaves the hold where it
    was. On `workflow:implementing` a settled `discussion` plan is no ending;
    which pull request still is that plan is the rule of
    `implementing.handler._recorded_pr_is_the_plan`, handed the head this same
    reading took.
    """
    linked = _terminal_reading._linked_pull_request(
        gh, issue, state, "checking whether its work has already ended",
    )
    if not linked.was_read or linked.state not in _ENDED_PR_STATES:
        return False
    if label == WorkflowLabel.IMPLEMENTING and _implementing_handler._recorded_pr_is_the_plan(state, linked.head):
        return False
    log.info(
        "issue=#%s has spent every agent run it is allowed and records a pull "
        "request that has merged or been closed; letting the tick reach the "
        "terminal that ends it",
        issue.number,
    )
    return True
