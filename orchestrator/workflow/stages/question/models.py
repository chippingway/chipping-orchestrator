# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one question tick hands between its owners."""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import record_admission as _record_admission
from orchestrator.workflow.stages.question import state as _state


@dataclass
class _QuestionRun:
    """One question tick: its handles, the state read at its top, its road, and its cleanup policy.

    `keep_worktree` opens holding whatever the prior park implies, so a run that
    never reaches its disposition still tears down (or preserves) the right tree.
    `state` is the one object the session id, the run's accounting, and the park
    are staged on, since the park writes it whole. `route` is settled at the top
    and never revised: a resume clears the `awaiting_human` it is read off before
    the park that reports it.
    """
    gh: GitHubClient
    spec: _config_models.RepoSpec
    issue: Issue
    state: PinnedState
    keep_worktree: bool
    route: str

    @classmethod
    def start(
        cls, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue,
    ) -> _QuestionRun:
        state = _record_admission.admitted_state(gh, issue)
        return cls(
            gh=gh,
            spec=spec,
            issue=issue,
            state=state,
            keep_worktree=(
                state.get(_pinned_keys.PARK_REASON) in _state._UNSAFE_QUESTION_PARKS
            ),
            route=(
                _state._ROUTE_QUESTION_RESUME
                if state.get(_pinned_keys.AWAITING_HUMAN)
                else _state._ROUTE_QUESTION_ROUND
            ),
        )


@dataclass(frozen=True)
class _QuestionOutcome:
    """The park an assessment selected, None for none, with the cleanup policy it requires.

    `answer` and `dirty_files` are what that park's comment quotes.
    """
    park_reason: str | None
    keep_worktree: bool
    answer: str = ""
    dirty_files: tuple[str, ...] = ()
