# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the locked session's resume over a mid-implementation edit came back with, and what is made of it.

Which answer publishes, is acknowledged, or parks is
`docs/state-machine.md#user-content-drift-detection`. An `ACK:` or a question
hands the run's report to nobody, so neither is said before the run's own
capture is settled for it (`captured_report.parks_beside_the_capture`).
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.dev_session import parks as _parks, session_read as _session_read
from orchestrator.workflow.dev_session.captured_report import parks_beside_the_capture
from orchestrator.workflow.dev_session.state import _SILENT_PARK_COUNT
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_settlement as _delivery_settlement,
    guards as _guards,
    messages as _messages,
)
from orchestrator.workflow.stages.implementing import (
    candidate_recovery as _candidate_recovery,
    disposition as _disposition,
    models as _models,
)
from orchestrator.workflow.stages.implementing.drift_models import _ImplementingDriftRun


def _dispose_implementing_drift(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    drift: _ImplementingDriftRun,
) -> None:
    if (
        _guards._ignore_if_never_invoked(issue, drift.agent_result)
        or _guards._ignore_if_interrupted(issue, drift.agent_result)
        or drift.paused
    ):
        return
    # Every run that consumes nothing has returned by now, so what is left was
    # started on the prompt.
    _delivery_settlement.settle(drift.delivery, state)
    # A quota stop's commit publishes only over a tree provably clean, for
    # the reason `disposition._dispose_agent_result` gives.
    held = (
        _session_read._is_session_limit(drift.agent_result)
        and not _worktree_status._worktree_status(drift.worktree).is_clean
    )
    publishes = not held and drift.publishes(spec, state)
    if publishes:
        _candidate_recovery._publish_committed_work(
            gh, spec, issue, state,
            _models._AgentWork(drift.agent_result, drift.worktree),
        )
    elif drift.agent_result.timed_out:
        _disposition._park_agent_timeout(gh, issue, state, _guards._ParkedRun(
            drift.agent_result, _guards._ROUTE_DEV_DRIFT_RESUME, before_sha=drift.before_sha,
        ))
    elif parks_beside_the_capture(gh, issue, state, drift.agent_result, unread=publishes is None):
        _answers_in_words(gh, issue, state, drift)
    gh.write_pinned_state(issue, state)


def _answers_in_words(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState, drift: _ImplementingDriftRun,
) -> None:
    """Post the session's `ACK:` that the existing work satisfies the edit, or park whatever else it answered."""
    ack_reason = drift.ack_reason()
    if not ack_reason:
        _parks._on_question(gh, issue, state, _guards._ParkedRun(
            drift.agent_result, _guards._ROUTE_DEV_DRIFT_RESUME, before_sha=drift.before_sha,
        ))
        return
    _post_drift_ack(gh, issue, state, ack_reason)


def _post_drift_ack(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState, reason: str,
) -> None:
    """Post a developer's `ACK:` that the existing work satisfies an edit, quoting
    `reason`, and clear the silent-park streak, staged for the caller to write.

    The streak is cleared because the session answered, so it is not the
    poisoned one the streak is counting.
    """
    _comments._post_issue_comment(
        gh, issue, state,
        ":speech_balloon: dev session reports the existing "
        f"work satisfies the edit:\n\n{_messages._as_blockquote(reason)}",
    )
    state.set(_SILENT_PARK_COUNT, 0)
