# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Umbrella resolution receipts, cycle retirement, and final issue closure.

What a retirement drops and keeps, and how the receipt is scoped, are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared
split actually does").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    issue_usage as _issue_usage,
)
from orchestrator.workflow.late_split import endings as _endings, state as _late_state
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


_RESOLVED_MARKER = (
    "<!--orchestrator-umbrella-resolved:issue={issue}"
    ":cycle={cycle}:generation={generation}-->"
)


def _retired_cycle(state: PinnedState) -> LateGeneration:
    """Stage the drop of a finished cycle, and answer the generation dropped, for putting it back.

    Its two ledgers are carried across, since an obligation does not stop being
    owed because the identity written beside it was cleared, and the id of a
    live cycle is recorded beside them as retired.
    """
    live = _late_state.read_late_generation(state)
    _late_state.write_late_generation(state, LateGeneration(
        obligations=live.obligations,
    ))
    if live.is_present:
        _endings.record_retired_cycle(state, live.cycle_id)
    return live


def _resolution_said(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> None:
    """Say that every child resolved, with what the issue cost.

    The caller gates it on the stamp, so a pass that died between this comment
    and the write that stamps it says it again -- save a post-publication
    split's, whose receipt the thread is asked for first.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.publication.is_complete:
        _comments._post_issue_comment(
            gh, issue, state, _resolution_body(state),
        )
        return
    marker = _resolved_marker(issue, generation)
    if _comments.said_under(gh, issue, marker) is not None:
        return
    _comments._post_issue_comment(
        gh, issue, state, f"{_resolution_body(state)}\n\n{marker}",
    )


def _resolution_body(state: PinnedState) -> str:
    """The sentence a resolved umbrella owes its thread, and its cost where a run was counted."""
    close_body = ":white_check_mark: all children resolved; closing umbrella issue."
    verdict = _issue_usage._format_issue_usage_verdict(state)
    if not verdict:
        return close_body
    return f"{close_body}\n\n{verdict}"


def _resolved_marker(issue: Issue, generation: LateGeneration) -> str:
    """The receipt this cycle's resolution sentence carries."""
    return _RESOLVED_MARKER.format(
        issue=issue.number,
        cycle=generation.cycle_id,
        generation=generation.generation,
    )


def _finished_umbrella(gh: GitHubClient, issue: Issue) -> None:
    """Hand a resolved umbrella its terminal label and close it.

    A pass that died before the label leaves an owner the umbrella poll can
    finish, or the closed-owner sweep can label once it is closed; one that
    died before the close leaves an open `done` issue for a human to close.
    """
    gh.set_workflow_label(issue, WorkflowLabel.DONE)
    _closed_umbrella(issue)


def _closed_umbrella(issue: Issue) -> None:
    """Close the issue an umbrella's terminal has just resolved; a failure is only logged."""
    try:
        issue.edit(state="closed")
    except Exception:
        log.exception(
            "issue=#%s could not close umbrella after children done",
            issue.number,
        )
