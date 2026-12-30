# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a pending captured completion is owed, decided, and then read again behind the last fetch before its effect.

The readings an admission takes (`completion_admission`) are requests a human
can land a move between, so every reading the effect stands on that a pinned
comment cannot carry is taken again behind one more fetch of the issue, the
effect standing only where each answers as it did. A handoff repeats all of
them and a retirement the one that proved it (`_REREADS`); a relabel is
answered by that fetch itself, and every other proof, read off the pinned
comment, binds the retirement's own commit (`completion_evidence.DecidedOn`). Why, and
what an answer that differs leaves, is "The captured-completion recovery" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    completion_admission as _admission,
    completion_recovery_models as _models,
    completion_sources as _sources,
    completion_state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

_Standing = _models.Standing
_Reason = _models.Reason

_MOVED_BEHIND = _models.Decision(_Standing.UNCERTAIN, _Reason.MOVED_BEHIND)


def decided(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: WorkflowLabel | None,
    state: PinnedState,
) -> _models.Decision:
    """What the pending capture `state` carries is owed, its effect's readings taken again behind the last fetch.

    An answer that makes no effect -- a hold, or a wait -- is the
    admission's own, with nothing read again.
    """
    decision = _admission.decided(gh, spec, issue, label, state)
    if decision.standing is not _Standing.INVALID and decision.admitted is None:
        return decision
    fresh = _admission.live_issue(gh, issue, label)
    if isinstance(fresh, _models.Decision):
        return fresh
    return _repeated(_Reading(gh, spec, fresh, label, state), decision)


@dataclass(frozen=True)
class _Reading:
    """The world an effect is read again in: the issue as its last fetch read it, beside the dispatch's record."""

    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    label: WorkflowLabel | None
    state: PinnedState

    def issue_answer(self) -> _models.Decision | None:
        """Why the issue reads as work ended, or its requirements as moved or unread, or None."""
        return _admission.issue_refusal(self.gh, self.issue, self.label, self.state)

    def checkout_answer(self) -> _models.Decision | None:
        """Why the branch or the checkout is not proven the one the capture reported from, or None."""
        capture = _state.read(self.state)
        return _sources.checkout_refusal(self.spec, self.issue.number, self.state, capture)

    def pull_request_answer(self) -> _models.Decision | str | None:
        """The head the recorded pull request stands on, None where none is recorded, or why it refuses."""
        return _sources.pull_request_head(self.gh, self.state, _state.read(self.state))


# The proofs of staleness a pinned comment cannot carry and `live_issue` does not answer, each by its own reading.
_REREADS: MappingProxyType[_Reason, Callable[[_Reading], object]] = MappingProxyType({
    _Reason.ENDED: _Reading.issue_answer,
    _Reason.REQUIREMENTS_MOVED: _Reading.issue_answer,
    _Reason.CHECKOUT_MOVED: _Reading.checkout_answer,
    _Reason.PULL_REQUEST_ENDED: _Reading.pull_request_answer,
    _Reason.PULL_REQUEST_MOVED: _Reading.pull_request_answer,
})


def _repeated(reading: _Reading, decision: _models.Decision) -> _models.Decision:
    """`decision`, where every reading its effect stands on answers the same taken again in `reading`; else a hold."""
    if decision.admitted is not None:
        return _admitted_again(reading, decision.admitted)
    reread = _REREADS.get(decision.reason)
    if reread is None:
        return decision
    again = reread(reading)
    return decision if again == decision else _held(again)


def admitted_again(admitted: _models.AdmittedCompletion) -> _models.Decision:
    """`admitted` read again behind a fresh fetch of its issue, as a handoff's effect is: APPLICABLE, or a hold."""
    fresh = _admission.live_issue(admitted.gh, admitted.issue, admitted.label)
    if isinstance(fresh, _models.Decision):
        return fresh
    reading = _Reading(admitted.gh, admitted.spec, fresh, admitted.label, admitted.state)
    return _admitted_again(reading, admitted)


def _admitted_again(reading: _Reading, admitted: _models.AdmittedCompletion) -> _models.Decision:
    """`admitted` handed on with the issue `reading` fetched, where it, its checkout, and its PR still admit it."""
    refused = reading.issue_answer() or reading.checkout_answer()
    head = None if refused else reading.pull_request_answer()
    if refused is None and head == admitted.pull_request_head:
        return _models.Decision(_Standing.APPLICABLE, admitted=admitted.refetched(reading.issue))
    return _held(refused or head)


def _held(again: object) -> _models.Decision:
    """The hold a reading taken again makes where it answered otherwise: its own where nobody could take it."""
    unread = isinstance(again, _models.Decision) and again.standing is _Standing.UNCERTAIN
    return again if unread else _MOVED_BEHIND
