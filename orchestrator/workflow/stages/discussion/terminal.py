# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a discussion stops being worked, and what it holds on to until then.

The recorded plan's pull request is asked about first, then on a closed issue
the one an unfinished publication may have left unrecorded, and the close is the
whole signal only once there is neither. What each answer ends or holds is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

import logging

from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import pull_request_reads as _pr_reads
from orchestrator.github.issues import (
    _ISSUE_STATE_CLOSED,
    _ISSUE_STATE_OPEN,
    _STATE_ATTR,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    terminal_context as _terminal_context,
    terminal_effects as _terminal_effects,
)
from orchestrator.workflow.stages.discussion import (
    models as _models,
    plan_terminal as _plan_terminal,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

_OPEN_PR_STATE = "open"


def _drain_discussion_terminals(run: _models._DiscussionRun) -> bool:
    """True when this tick is over before any round could open.

    An OPEN issue with no published plan on record has nothing here to decide.
    """
    if _state._plan_published(run.state):
        return _plan_terminal._drain_plan_pr(run)
    if not _issue_closed(run.issue):
        return False
    return _finalize_closed_discussion(run)


def _issue_closed(issue) -> bool:
    """Whether the issue this discussion is on is closed."""
    return getattr(
        issue, _STATE_ATTR, _ISSUE_STATE_OPEN,
    ) == _ISSUE_STATE_CLOSED


def _finalize_closed_discussion(run: _models._DiscussionRun) -> bool:
    """Decide a closed issue with no plan PR on record; always True.

    Where a publication marker stands the branch is resolved first, and a record
    the resolver refuses raises `naming.BranchRefused` with nothing written.
    """
    if not run.state.get(_state._PUBLISHING_SHA):
        _reject_closed_discussion(run)
        return True
    branch = _plan_branch(run)
    plan_pr = _interrupted_plan_pr(run, branch)
    if plan_pr is _pr_reads.PR_LOOKUP_UNREADABLE:
        log.warning(
            "issue=#%s holding a closed discussion: GitHub could not say "
            "whether its unfinished publication is on a pull request",
            run.issue.number,
        )
        return True
    if plan_pr is None:
        _reject_closed_discussion(run)
        return True
    if run.gh.pr_state(plan_pr) != _OPEN_PR_STATE:
        _record_recovered_pr(run, plan_pr, branch)
        _plan_terminal._finalize_by_pr_state(run, plan_pr)
    return True


def _interrupted_plan_pr(run: _models._DiscussionRun, branch: str):
    """The pull request an unfinished publication left behind, if there is one.

    None covers both ways there is nothing to find: no publication was in
    flight at all, and one was but no pull request carries the commit it named.
    `PR_LOOKUP_UNREADABLE` is GitHub not having answered.
    """
    in_flight = run.state.get(_state._PUBLISHING_SHA)
    if not in_flight:
        return None
    return run.gh.find_pr_for_commit(
        branch=branch,
        base=run.spec.base_branch,
        head_sha=str(in_flight),
    )


def _plan_branch(run: _models._DiscussionRun) -> str:
    """The branch the publication pushes to, as the record resolves it."""
    return _naming._resolve_branch_name(
        run.state, run.spec, run.issue.number,
    )


def _record_recovered_pr(
    run: _models._DiscussionRun, plan_pr, branch: str,
) -> None:
    """Stage the pull request this issue is about to be finalized against.

    The terminal tail reads the number and the branch it reaps off pinned state.
    The plan path is deliberately NOT written beside them. That record is the
    publication's claim to have validated an artifact, and nothing here
    inspected one; the issue is ending either way, and a claim nobody checked
    would outlive it in the pinned comment.
    """
    run.state.set(_pinned_keys.BRANCH, branch)
    run.state.set(_pinned_keys.PR_NUMBER, plan_pr.number)
    run.state.set(_state._PUBLISHING_SHA, None)


def _reject_closed_discussion(run: _models._DiscussionRun) -> None:
    """Finalize a close with no plan PR as `rejected`: no pull request event, nothing torn down."""
    _terminal_effects._finalize_closed_issue_with_open_pr(
        _terminal_context._ReviewTerminalContext(
            gh=run.gh,
            spec=run.spec,
            issue=run.issue,
            state=run.state,
            pr=None,
            stage=_state._DISCUSSION_STAGE,
        ),
    )
