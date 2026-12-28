# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist terminal stamps, labels, usage verdicts, and events before closing and cleanup.

Merged and rejected work retain their effect order and event attribution.
A human-closed issue with an open publication records its end while leaving
that publication available to its own terminal decision.

Every ending's event -- `pr_merged`, `pr_closed_without_merge` from a drained
arc, and the one a closed issue's closed pull request is said in -- is built
by `_emit_terminal_event`, with the conflict round the context attributes
(`terminal_context._ReviewTerminalContext.conflict_round`), a conflict stage's
unrecorded round reading 0 -- save the closed issue's, which carries the round
as recorded, absent where none was, whatever label the issue wears.
"""
from __future__ import annotations

import logging

from orchestrator.git.worktrees import terminal as _worktree_terminal
from orchestrator.github.issues import (
    _ISSUE_STATE_CLOSED,
    _ISSUE_STATE_OPEN,
    _STATE_ATTR,
)
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    issue_usage as _issue_usage,
    terminal_context as _terminal_context,
    terminal_reading as _terminal_reading,
    usage as _usage,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_CLOSED_WITHOUT_MERGE = "pr_closed_without_merge"


def _close_terminal_issue(
    context: _terminal_context._ReviewTerminalContext, error_message: str,
) -> None:
    try:
        context.issue.edit(state=_ISSUE_STATE_CLOSED)
    except Exception:
        log.exception(
            "issue=#%s %s", context.issue.number, error_message,
        )


def _cleanup_review_terminal(context: _terminal_context._ReviewTerminalContext) -> None:
    _worktree_terminal._cleanup_terminal_branch(
        context.gh,
        context.spec,
        context.issue.number,
        branch=_worktree_terminal._recorded_branch(
            context.state, context.spec, context.issue.number,
        ),
    )


def _finalize_merged_pr(
    context: _terminal_context._ReviewTerminalContext,
    *,
    close_error: str,
    close_if_open_only: bool = False,
) -> None:
    context.state.set("merged_at", _usage._now_iso())
    context.gh.set_workflow_label(context.issue, WorkflowLabel.DONE)
    _issue_usage._post_issue_usage_verdict(context.gh, context.issue, context.state)
    context.gh.write_pinned_state(context.issue, context.state)
    _emit_terminal_event(context, "pr_merged", merge_method="external")
    if (
        not close_if_open_only
        or getattr(context.issue, _STATE_ATTR, _ISSUE_STATE_OPEN) != _ISSUE_STATE_CLOSED
    ):
        _close_terminal_issue(context, close_error)
    _cleanup_review_terminal(context)


def _finalize_rejected_pr(context: _terminal_context._ReviewTerminalContext) -> None:
    context.state.set("closed_without_merge_at", _usage._now_iso())
    context.gh.set_workflow_label(context.issue, WorkflowLabel.REJECTED)
    _issue_usage._post_issue_usage_verdict(context.gh, context.issue, context.state)
    context.gh.write_pinned_state(context.issue, context.state)
    _emit_terminal_event(context, _CLOSED_WITHOUT_MERGE)
    _close_terminal_issue(context, "could not close after reject")
    _cleanup_review_terminal(context)


def _finalize_closed_issue_with_open_pr(context: _terminal_context._ReviewTerminalContext) -> None:
    context.state.set("closed_without_merge_at", _usage._now_iso())
    context.gh.set_workflow_label(context.issue, WorkflowLabel.REJECTED)
    _issue_usage._post_issue_usage_verdict(context.gh, context.issue, context.state)
    context.gh.write_pinned_state(context.issue, context.state)


def _emit_closed_pr_rejection(context: _terminal_context._ReviewTerminalContext) -> None:
    # The round as recorded rather than as the context attributes it: an issue
    # a hand-off fetched afresh can reach this under `resolving_conflict`, and
    # a round it never recorded is left out rather than reported as 0.
    _emit_terminal_event(context, _CLOSED_WITHOUT_MERGE, round_as_recorded=True)
    _cleanup_review_terminal(context)


def _emit_terminal_event(
    context: _terminal_context._ReviewTerminalContext,
    event: str,
    *,
    round_as_recorded: bool = False,
    **extras: str,
) -> None:
    """Record the audit event a pull request's ending is said in, attributed to the rounds the state counted.

    The conflict round is the one the context attributes; `round_as_recorded`
    takes it as the state recorded it instead, left out where none was.
    `extras` are the event's own fields (`pr_merged`'s `merge_method`),
    recorded between the head and the round counts.
    """
    conflict_round = context.state.get(_pinned_keys.CONFLICT_ROUND) if round_as_recorded else context.conflict_round
    context.gh.emit_event(
        event,
        issue_number=context.issue.number,
        stage=context.stage,
        pr_number=context.pr_number,
        sha=getattr(context.pr.head, _terminal_reading._HEAD_SHA_ATTR, None) or None,
        **extras,
        review_round=int(context.state.get(_pinned_keys.REVIEW_ROUND) or 0),
        conflict_round=conflict_round,
        retry_count=context.state.get(_pinned_keys.RETRY_COUNT),
    )
