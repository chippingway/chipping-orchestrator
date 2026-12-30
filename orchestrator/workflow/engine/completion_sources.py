# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the branch, the checkout, and the pull request a pending capture reported on are still the issue's.

A mismatch is proved, and makes the capture INVALID, only against a reading that
could be taken; one that could not leaves it UNCERTAIN. Nothing here adopts, resets,
recreates, or deletes a checkout. Which branch, checkout, and pull request
heads a road's report may stand on is "The captured-completion recovery" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _probes
from orchestrator.git.worktrees import evidence as _evidence, naming as _naming, paths as _paths
from orchestrator.git.worktrees.models import ProbeAnswer
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    completion_frozen as _frozen,
    completion_records as _records,
    completion_recovery_models as _models,
    completion_routes as _routes,
    stage_targets as _stage_targets,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_OPEN = "open"

_REFRESH = _routes.CompletionRoute.REPORT_REFRESH

# The labels a run may report under while the recorded pull request is still
# the `discussion` stage's plan: the implementation's, and a late revision of
# a candidate adjudicated before its publication.
_PLANNED_ROADS = frozenset((WorkflowLabel.IMPLEMENTING, WorkflowLabel.DECOMPOSING))

_UNPROVEN = _models.Decision(_models.Standing.UNCERTAIN, _models.Reason.CHECKOUT_UNPROVEN)

_UNREAD = _models.Decision(_models.Standing.UNCERTAIN, _models.Reason.PULL_REQUEST_UNREAD)


def checkout_refusal(
    spec: _config_models.RepoSpec,
    issue_number: int,
    state: _pinned_state.PinnedState,
    capture: _records.CompletionCapture,
) -> _models.Decision | None:
    """Why the branch and checkout `capture` reported from are not proven the issue's to hand on, or None."""
    branch = _naming._admitted_branch(state, spec, issue_number)
    if branch is None:
        return _models.Decision(_models.Standing.UNCERTAIN, _models.Reason.BRANCH_REFUSED)
    if branch != capture.run.branch:
        return _models.Decision(_models.Standing.INVALID, _models.Reason.BRANCH_MOVED)
    head = _own_head(spec, issue_number, capture)
    if not head:
        return _UNPROVEN
    if head != capture.run.source_sha:
        return _models.Decision(_models.Standing.INVALID, _models.Reason.CHECKOUT_MOVED)
    return None


def pull_request_head(
    gh: _client.GitHubClient, state: _pinned_state.PinnedState, capture: _records.CompletionCapture,
) -> _models.Decision | str | None:
    """The head the recorded pull request stands on, None where none is recorded, or why it refuses the capture."""
    if state.get(_pinned_keys.PR_NUMBER) is None:
        return None
    reading = _pull_request_reading(gh, state.get(_pinned_keys.PR_NUMBER))
    if reading is None:
        return _UNREAD
    return _reading_refusal(gh, state, capture, reading) or reading.head


@dataclass(frozen=True)
class _PullRequestReading:
    """What one read of the recorded pull request said: its state, and its head's branch, commit, and repository."""

    state: str
    branch: str | None
    head: str | None
    repository: str | None


def _reading_refusal(
    gh: _client.GitHubClient,
    state: _pinned_state.PinnedState,
    capture: _records.CompletionCapture,
    reading: _PullRequestReading,
) -> _models.Decision | None:
    """Why the pull request `reading` read refuses `capture`, or None where it is the run's or the discussion's plan."""
    if capture.handoff.origin in _PLANNED_ROADS:
        implementing = importlib.import_module(_stage_targets._IMPLEMENTING_HANDLER_OWNER)
        if implementing._recorded_pr_is_the_plan(state, reading.head):
            return None
    if reading.state != _OPEN:
        return _models.Decision(_models.Standing.INVALID, _models.Reason.PULL_REQUEST_ENDED)
    frozen = capture.handoff.frozen
    # A refresh pushes nothing, so its pull request may stand only on the commit it reported on.
    owed_its_push = () if capture.handoff.route is _REFRESH else (
        capture.run.before_sha,
        *_frozen.published_over(state, frozen),
        *_frozen.late_published_over(state, frozen),
    )
    on_the_run = reading.head in {capture.run.source_sha, *owed_its_push}
    own_branch = reading.branch == capture.run.branch and gh.is_own_repository(reading.repository)
    if not (own_branch and on_the_run):
        return _models.Decision(_models.Standing.INVALID, _models.Reason.PULL_REQUEST_MOVED)
    return None


def _own_head(spec: _config_models.RepoSpec, issue_number: int, capture: _records.CompletionCapture) -> str:
    """The head of the issue's own checkout, where it is the one `capture` ran in; "" where nothing proves that.

    The head is proved a commit this store holds before it is answered: a
    ref pointed at an object the store does not hold still names one, and
    that name compared with the commit reported on would read as a checkout
    that moved rather than one nobody can read.
    """
    worktree = _paths._worktree_path(spec, issue_number)
    if str(worktree) != capture.run.worktree:
        return ""
    if _evidence._checkout_identity(spec, issue_number, worktree) is not ProbeAnswer.CONFIRMED:
        return ""
    head = _probes._head_sha(worktree)
    return head if head and _probes._commit_present(worktree, head, peeled=False) else ""


def _pull_request_reading(gh: _client.GitHubClient, recorded: object) -> _PullRequestReading | None:
    """One whole read of the pull request `recorded` names, or None where it names none, or none was read whole.

    A failure of any request answers for them all -- the lazy reads behind the
    pull request included -- and a reading missing its
    head's branch, commit, or repository is no reading: what it cannot say is
    exactly what would tell a pull request that moved from one that did not.
    """
    number = _pinned_values.as_recorded_number(recorded)
    if number is None:
        return None
    try:
        reading = _read_whole(gh, number)
    except Exception:  # noqa: BLE001 - a pull request nobody could read holds the capture, never invalidates it
        log.warning("PR #%d could not be read to admit a captured completion over it", number)
        return None
    whole = reading.branch and reading.head and reading.repository
    return reading if whole else None


def _read_whole(gh: _client.GitHubClient, number: int) -> _PullRequestReading:
    """The pull request `number`, its state, and its head's branch, commit, and repository, as read now."""
    pull_request = gh.get_pr(number)
    head = getattr(pull_request, "head", None)
    return _PullRequestReading(
        state=gh.pr_state(pull_request),
        branch=getattr(head, "ref", None),
        head=getattr(head, "sha", None),
        repository=getattr(getattr(head, "repo", None), "full_name", None),
    )
