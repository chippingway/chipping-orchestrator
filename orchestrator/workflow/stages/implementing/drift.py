# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a mid-implementation edit to the requirements is answered with.

Which road answers it, and what each settles, is
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    captured_report as _captured_report,
    completion_roads as _completion_roads,
    drift_road as _drift_road,
    resume as _resume,
    resume_request as _resume_request,
    state as _dev_state,
    worktree as _worktree,
)
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_settlement as _delivery_settlement,
    drift_delivery as _drift_delivery,
    retry_ledger as _retry_ledger,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import (
    drift_disposition as _drift_disposition,
    drift_preflight as _drift_preflight,
    models as _models,
)
from orchestrator.workflow.stages.implementing.drift_models import _ImplementingDriftRun
from orchestrator.workflow.stages.implementing.state import _EDIT_OWNS_THE_TICK
from orchestrator.workflow.state import WorkflowLabel


def _handle_user_content_drift(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
) -> str:
    """Answer an edit to the requirements, and say what it leaves the rest of the tick.

    Re-decomposing over code that exists would be too disruptive, so the developer decides what the new body
    means: one whose `dev_agent` command is pinned is resumed on the edit and owns the tick, except beside an
    UNSPENT continuation. That edit, like one no command is pinned for, is the pre-session road's.
    """
    if state.get(_dev_state._DEV_AGENT) and not _retry_ledger._grant_is_unspent(state):
        _resume_dev_on_implementing_drift(gh, spec, issue, state)
        return _EDIT_OWNS_THE_TICK
    return _drift_preflight._handle_pre_session_drift(gh, spec, issue, state)


def _run_implementing_drift_resume(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    checkout: _completion_roads.RoadCheckout,
) -> _ImplementingDriftRun:
    answered = _drift_delivery._drift_resume_prompt(gh, issue, state)
    resumed = _resume._resume_dev_with_text(_resume_request._DevResumeRequest(
        gh, spec, issue, state, answered.text,
        # What a fresh session behind this resume is re-grounded on too, so
        # it reads no newer thread than the record this tick settles.
        delivery=answered.delivery,
        completion=_drift_road.road(
            WorkflowLabel.IMPLEMENTING, state, _drift_road.DriftReading.settled_by(answered.delivery, state), checkout,
        ),
    ))
    captured = _captured_report.pending_source(state, resumed[1])
    return _ImplementingDriftRun.finished(checkout.before_sha, resumed, answered.delivery, captured)






def _resume_dev_on_implementing_drift(
    gh: _client.GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: _pinned_state.PinnedState,
) -> None:
    # Resolved and prepared ahead of the notice, so a refusal of either comes
    # before anything is said or run.
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    worktree = _worktree._ensure_resume_worktree(spec, issue, state)
    _comments._post_issue_comment(
        gh, issue, state,
        ":pencil2: issue body changed; resuming dev session with "
        "the updated requirements.",
    )
    drift = _run_implementing_drift_resume(
        gh, spec, issue, state, _drift_road.launched_in(spec, issue.number, state, worktree),
    )
    state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    state.set(_pinned_keys.BRANCH, branch)
    _drift_disposition._dispose_implementing_drift(gh, spec, issue, state, drift)


def _settle_edit_on_the_spawn(
    state: _pinned_state.PinnedState, prepared: _models._PreparedDevRun,
) -> None:
    """Settle a pre-session edit against the spawn started on it.

    Clearing a park to let this tick spawn delivers nothing to anybody, so what
    the edit is recorded as answered by is the fresh prompt below it: the
    conversation that prompt quoted, and only for a run started on it. A resume,
    which settles its own batch, and a recovered publication no agent ran for
    carry no record here.
    """
    if prepared.delivery is not None and prepared.agent_result.invoked:
        _delivery_settlement.settle(prepared.delivery, state)
