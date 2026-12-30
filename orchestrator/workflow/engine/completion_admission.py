# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a pending captured completion still answers what the issue is, read afresh over everything it stands on.

Each reading is asked in turn until one answers
(`completion_recovery_models.Decision`). What each one reads, and what each
answer leads to, is "The captured-completion recovery" at
`docs/state-machine.md#pinned-state`.

Nothing here writes to GitHub, charges a run, clears a park, or grants an
invocation.
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import issues as _issues, labels as _labels
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    completion_checkpoint as _checkpoint,
    completion_commits as _commits,
    completion_prerequisites as _prerequisites,
    completion_records as _records,
    completion_recovery_models as _models,
    completion_sources as _sources,
    completion_state as _state,
    prompt_context as _prompt_context,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_Standing = _models.Standing
_Reason = _models.Reason

_TERMINAL_LABELS = frozenset((WorkflowLabel.DONE, WorkflowLabel.REJECTED))

_WAITING_LABELS = frozenset((WorkflowLabel.BLOCKED, WorkflowLabel.READY))

_DAMAGED = _models.Decision(_Standing.DAMAGED, _Reason.DAMAGED)

_RECORD_UNREAD = _models.Decision(_Standing.UNCERTAIN, _Reason.RECORD_UNREAD)

_ISSUE_UNREAD = _models.Decision(_Standing.UNCERTAIN, _Reason.ISSUE_UNREAD)

_ENDED = _models.Decision(_Standing.INVALID, _Reason.ENDED)

# What a read-back refused for says about the capture itself, where it says
# anything: every other refusal is a comment that would not read as current.
_REFUSED_AS = MappingProxyType({
    _commits.CheckpointRefusal.DAMAGED: _DAMAGED,
    _commits.CheckpointRefusal.FOREIGN: _models.Decision(_Standing.DAMAGED, _Reason.NOT_THIS_RECORD),
    _commits.CheckpointRefusal.OTHER_CYCLE: _models.Decision(_Standing.DAMAGED, _Reason.NOT_THIS_RECORD),
})


def decided(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: WorkflowLabel | None,
    state: PinnedState,
) -> _models.Decision:
    """What the pending capture `state` carries is owed, decided under the label the dispatch resolved.

    `state` is the dispatcher's admitted reading; the capture's read-back lays
    the comment's own capture back onto it, and a comment that moved since
    withholds it and holds the capture. Only an APPLICABLE answer carries the
    handoff.
    """
    capture = _state.read(state)
    refused = _record_refusal(gh, issue, state, capture)
    if refused is not None:
        return refused
    fresh = live_issue(gh, issue, label)
    if isinstance(fresh, _models.Decision):
        return fresh
    refused = (
        _road_refusal(fresh, label, state, capture)
        or _prerequisites.anchor_refusal(state)
        or _prerequisites.road_refusal(state, capture)
    )
    refused = refused or (
        _requirements_refusal(gh, fresh, state, capture)
        or _sources.checkout_refusal(spec, issue.number, state, capture)
        or _prerequisites.accounting_refusal(state, capture)
    )
    if refused is not None:
        return refused
    head = _sources.pull_request_head(gh, state, capture)
    if isinstance(head, _models.Decision):
        return head
    return _models.Decision(_Standing.APPLICABLE, admitted=_models.AdmittedCompletion(
        gh=gh, spec=spec, issue=fresh, label=label, state=state, capture=capture, pull_request_head=head,
    ))


def _record_refusal(
    gh: GitHubClient, issue: Issue, state: PinnedState, capture: object,
) -> _models.Decision | None:
    """Why the capture, read back afresh and bound to its invocation, is not a pending one to decide on; or None."""
    if not isinstance(capture, _records.CompletionCapture):
        return _DAMAGED
    answer = _checkpoint.read_back(gh, issue, state, capture.invocation)
    if answer.status is _commits.CheckpointStatus.REFUSED:
        return _REFUSED_AS.get(answer.refusal, _RECORD_UNREAD)
    if answer.stage is not _records.CaptureStage.PENDING or state.withheld:
        return _RECORD_UNREAD
    return None


def live_issue(gh: GitHubClient, issue: Issue, label: WorkflowLabel | None) -> Issue | _models.Decision:
    """The issue fetched afresh, or a hold: unread, under a workflow label other than `label`, or hard-skipped."""
    try:
        fresh = gh.get_issue(issue.number)
    except Exception:  # noqa: BLE001 - an issue nobody could fetch holds the capture, never invalidates it
        log.warning("issue=#%d could not be fetched again to admit its captured completion", issue.number)
        return _ISSUE_UNREAD
    if _labels.hard_skip_control_label(fresh) is not None or gh.workflow_label(fresh) != label:
        return _ISSUE_UNREAD
    return fresh


def issue_refusal(
    gh: GitHubClient, fresh: Issue, label: WorkflowLabel | None, state: PinnedState,
) -> _models.Decision | None:
    """Why `fresh` reads as work ended, or its requirements as moved or unread, under `state`'s capture; or None."""
    if _issues.issue_is_closed(fresh) or label in _TERMINAL_LABELS:
        return _ENDED
    return _requirements_refusal(gh, fresh, state, _state.read(state))


def _road_refusal(
    fresh: Issue, label: WorkflowLabel | None, state: PinnedState, capture: _records.CompletionCapture,
) -> _models.Decision | None:
    """Why the road `capture` reported on is not the one the issue is on, or None."""
    if _issues.issue_is_closed(fresh) or label in _TERMINAL_LABELS:
        return _ENDED
    if label is None or label in _WAITING_LABELS:
        return _models.Decision(_Standing.WAITING, _Reason.WAITING)
    if label != capture.handoff.origin:
        return _models.Decision(_Standing.INVALID, _Reason.RELABELLED)
    return None


def _requirements_refusal(
    gh: GitHubClient, fresh: Issue, state: PinnedState, capture: _records.CompletionCapture,
) -> _models.Decision | None:
    """Why the requirements read afresh refuse `capture`, or None where they are the ones its handoff records."""
    try:
        revision = _prompt_context._delivered_thread(gh, fresh, state).requirements_revision or ""
    except Exception:  # noqa: BLE001 - a thread nobody could read holds the capture, never invalidates it
        log.warning("issue=#%d could not read its requirements to admit its captured completion", fresh.number)
        return _models.Decision(_Standing.UNCERTAIN, _Reason.REQUIREMENTS_UNREAD)
    if revision != capture.handoff.requirements_revision:
        return _models.Decision(_Standing.INVALID, _Reason.REQUIREMENTS_MOVED)
    return None
