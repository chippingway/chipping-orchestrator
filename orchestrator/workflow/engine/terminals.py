# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Route merged, rejected, and human-closed work through its terminal effects.

An unreadable pull request's ending is left for a later tick, and merged work
keeps priority over a closed issue's rejection path. Why both pull-request
endings come off one fetch is under
`docs/state-machine.md#_handle_implementing-label-workflowimplementing`.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.issues import (
    _ISSUE_STATE_CLOSED,
    _ISSUE_STATE_OPEN,
    _STATE_ATTR,
)
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    terminal_context as _terminal_context,
    terminal_effects as _terminal_effects,
    terminal_reading as _terminal_reading,
)
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")


def _finalize_if_pr_merged(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Flip the issue to `done` when its linked PR has already merged.

    Returns True when the helper finalized the issue; False when there is
    nothing to do (no `pr_number`, PR fetch failed, or PR is not merged).
    """
    linked = _terminal_reading._linked_pull_request(
        gh, issue, state, "checking for external merge",
    )
    if not linked.was_read or linked.state != _terminal_reading._MERGED:
        return False
    _terminal_effects._finalize_merged_pr(
        _terminal_context._terminal_context(gh, spec, issue, state, linked.pr),
        close_error="could not close after detecting external merge",
        close_if_open_only=True,
    )
    return True


def _pr_terminal_stops_the_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    linked: _terminal_reading._LinkedPullRequest | None = None,
) -> bool:
    """Both PR terminals off ONE reading, for a stage that carries neither.

    `linked` is a reading its caller has already acted on, and is the one the
    issue is ended by; with none handed in, one is taken here.

    Returns True when the issue was finalized and the caller must return.
    False for an issue that records no pull request, one whose pull request is
    open, and one this host could not read.
    """
    if linked is None:
        linked = _terminal_reading._linked_pull_request(
            gh, issue, state, "checking whether it has been merged or closed",
        )
    if not linked.was_read:
        return False
    return _finalized_pr_terminal(
        _terminal_context._terminal_context(gh, spec, issue, state, linked.pr), linked.state,
    )


def _terminal_stops_the_tick(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Both pull-request endings off one reading, then the closed issue behind
    them, for a stage that has taken no reading of its pull request itself.

    Returns True when the caller must return: the pull-request reading
    finalized the issue, or `_finalize_if_issue_closed` finalized or deferred
    a closed one. The closed issue is asked only of a pull request that read
    open, could not be read, or is not recorded, so a merge still wins over
    the rejection a closed issue earns.
    """
    if _pr_terminal_stops_the_tick(gh, spec, issue, state):
        return True
    return _finalize_if_issue_closed(gh, spec, issue, state)


def _finalized_pr_terminal(
    context: _terminal_context._ReviewTerminalContext, pr_state: str,
) -> bool:
    """Route one proved pull-request state: `done` for a merge, `rejected` for a close nobody merged."""
    if pr_state == _terminal_reading._MERGED:
        _terminal_effects._finalize_merged_pr(
            context,
            close_error="could not close after detecting external merge",
            close_if_open_only=True,
        )
        return True
    if pr_state == _ISSUE_STATE_CLOSED:
        _terminal_effects._finalize_rejected_pr(context)
        return True
    return False


def _drain_review_terminal(context: _terminal_context._ReviewTerminalContext) -> bool:
    if context.pr is None:
        return False
    pr_status = context.gh.pr_state(context.pr)
    if pr_status == "merged":
        _terminal_effects._finalize_merged_pr(context, close_error="could not close after merge")
        return True
    if pr_status == _ISSUE_STATE_CLOSED:
        _terminal_effects._finalize_rejected_pr(context)
        return True
    if getattr(context.issue, _STATE_ATTR, _ISSUE_STATE_OPEN) == _ISSUE_STATE_CLOSED:
        _terminal_effects._finalize_closed_issue_with_open_pr(context)
        return True
    return False


def _drain_review_pr_terminals(
    gh: GitHubClient,
    *context_args,
    stage: str,
) -> bool:
    """Drain the merged, the closed-unmerged, and the closed-issue ending off a PR the caller fetched.

    `pr=None`, from a caller whose own fetch failed, is a no-op returning False. A
    closed issue whose PR is still open is rejected with no
    `pr_closed_without_merge` and no branch cleanup.

    Returns True when an arc fired (caller must return immediately).
    Returns False when none fired (caller continues with the same `pr`).
    """
    spec, issue, state, pr = context_args
    return _drain_review_terminal(
        _terminal_context._ReviewTerminalContext(gh, spec, issue, state, pr, stage),
    )


def _finalize_if_issue_closed(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Flip a closed-but-not-merged issue to `rejected`.

    `pr_closed_without_merge` and the branch cleanup follow only where the linked
    PR is itself closed.

    Returns True when the caller must NOT continue the handler this
    tick: the issue was finalized to `rejected`, OR the issue is closed
    but the linked PR reads merged or could not be read (deferred to a
    later tick so a transient fetch failure cannot permanently mis-
    label a merged-PR issue, AND so the closed issue is not driven
    through normal dev / docs / reviewer work). Returns False only
    when the issue is still open and the handler should proceed.
    """
    if getattr(issue, _STATE_ATTR, _ISSUE_STATE_OPEN) != _ISSUE_STATE_CLOSED:
        return False
    linked_pr = _terminal_reading._closed_issue_pr(gh, issue, state)
    if linked_pr.defer:
        return True
    context = _terminal_context._ReviewTerminalContext(
        gh, spec, issue, state, linked_pr.pr,
        stage_name(gh.workflow_label(issue)),
    )
    _terminal_effects._finalize_closed_issue_with_open_pr(context)
    if linked_pr.pr is not None and gh.pr_state(linked_pr.pr) == _ISSUE_STATE_CLOSED:
        _terminal_effects._emit_closed_pr_rejection(context)
    return True
