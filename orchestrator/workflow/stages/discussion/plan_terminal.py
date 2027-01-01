# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the humans did with the plan, read off the pull request carrying it.

What each state of that pull request decides, and the tail the two endings
take, is in `docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

import logging

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    terminal_context as _terminal_context,
    terminal_effects as _terminal_effects,
)
from orchestrator.workflow.stages.discussion import models as _models, state as _state

log = logging.getLogger("orchestrator.workflow")

_MERGED_PR_STATE = "merged"

_CLOSED_PR_STATE = "closed"

_MERGE_CLOSE_ERROR = "could not close after the plan PR merged"


def _drain_plan_pr(run: _models._DiscussionRun) -> bool:
    """Finalize on what the plan PR has become, or hold the tick where it is.

    Always True: whatever the pull request turns out to be, no round opens while
    it is on record.
    """
    plan_pr = _plan_pr(run)
    if plan_pr is not None:
        _finalize_by_pr_state(run, plan_pr)
    return True


def _plan_pr(run: _models._DiscussionRun) -> object | None:
    """The recorded plan's pull request, or None, logged, where fetching it failed."""
    pr_number = int(run.state.get(_pinned_keys.PR_NUMBER))
    try:
        return run.gh.get_pr(pr_number)
    except Exception:
        log.exception(
            "issue=#%s could not fetch plan PR #%d; holding the discussion "
            "until it can be read", run.issue.number, pr_number,
        )
        return None


def _finalize_by_pr_state(run: _models._DiscussionRun, plan_pr) -> None:
    """Finalize to `done` on a merge and to `rejected` on a close without one.

    An open pull request changes nothing.
    """
    context = _terminal_context._ReviewTerminalContext(
        gh=run.gh,
        spec=run.spec,
        issue=run.issue,
        state=run.state,
        pr=plan_pr,
        stage=_state._DISCUSSION_STAGE,
    )
    pr_status = run.gh.pr_state(plan_pr)
    if pr_status == _MERGED_PR_STATE:
        _terminal_effects._finalize_merged_pr(
            context,
            close_error=_MERGE_CLOSE_ERROR,
            close_if_open_only=True,
        )
    elif pr_status == _CLOSED_PR_STATE:
        _terminal_effects._finalize_rejected_pr(context)
