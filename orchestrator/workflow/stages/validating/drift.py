# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A requirements edit that arrives while the issue is under review.

Re-decomposing at this point would throw away work the dev has already pushed,
so the edit resumes the locked dev session on the new body instead. A landed
fix bumps `review_round` and stays on `validating`: the reviewer has to read
the updated body against the new diff, and the round it already spent was
against a head the pull request has moved past.

The reviewer-side parks and the review cap opt out while no report is owed (`_defer_validating_drift`),
because the human's next comment there is not the developer's to answer.
`review_cap` is sharper still: the cap has consumed every round, so resuming
the dev would just re-park on it, and an edit beside the operator's
`/orchestrator add-review-rounds` would take the tick before the command is
parsed.

What a resume settles, what its report is stamped with, and what a deferral
records are in `docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from pathlib import Path

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_settlement as _delivery_settlement,
    drift as _engine_drift,
    drift_delivery as _drift_delivery,
    guards as _guards,
    report_delivery as _report_delivery,
    report_records as _records,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import (
    drift_road as _drift_road,
    resume as _dev_resume,
    resume_batch as _resume_batch,
    resume_request as _dev_resume_request,
    worktree as _dev_worktree,
)
from orchestrator.workflow.stages.validating import (
    drift_models as _drift_models,
    drift_outcomes as _outcomes,
    models as _models,
    report_settlement as _report_settlement,
    rounds as _rounds,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel


def _run_validating_drift(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState, worktree: Path,
) -> _drift_models._ValidatingDriftRun:
    checkout = _drift_road.launched_in(spec, issue.number, state, worktree)
    answered = _drift_delivery._drift_resume_prompt(gh, issue, state)
    worktree, agent_result, paused = _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        gh, spec, issue, state, answered.text,
        delivery=answered.delivery,
        completion=_drift_road.road(
            WorkflowLabel.VALIDATING, state, _drift_road.DriftReading.settled_by(answered.delivery, state),
            checkout, _drift_road.STOOD_DOWN,
        ),
    ))
    return _drift_models._ValidatingDriftRun(
        worktree, agent_result, checkout.before_sha, paused, answered.delivery,
    )


def _defer_validating_drift(state: PinnedState) -> bool:
    """Whether an edit waits for a reviewer round or the review cap's command rather than resuming the developer.

    A round already owed outranks the park that asked for it, because the park
    is gone by the time that round runs.

    Never while the pull request is still owed a report, whoever the round
    belongs to: no reviewer runs behind that debt.
    """
    if _report_delivery.owes_a_report(state):
        return False
    if state.get(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND):
        return True
    reason = state.get(_pinned_keys.PARK_REASON)
    return bool(
        state.get(_pinned_keys.AWAITING_HUMAN)
        and isinstance(reason, str)
        and reason in _state._REVIEWER_SIDE_PARK_REASONS | {_state._REASON_REVIEW_CAP}
    )


def _finish_validating_drift(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _drift_models._ValidatingDriftRun,
) -> None:
    if _resume_batch._counts_as_delivered(run.agent_result, run.paused):
        _delivery_settlement.settle(run.delivery, state)
    owed = _rounds._spends_next_round(state) if run.spends is None else run.spends
    outcome = _outcomes._post_user_content_change_result(
        gh,
        spec,
        issue,
        state,
        _models._DevFixRun(
            run.worktree,
            run.agent_result,
            run.before_sha,
            spends=owed,
            handed=_records.HandedRun(
                WorkflowLabel.VALIDATING, run.delivery.requirements_revision,
            ),
        ),
    )
    if _guards._ignore_if_interrupted(issue, run.agent_result):
        return
    if outcome == _state._OUTCOME_PUSHED:
        _rounds._bump_review_round(state, owed)
    gh.write_pinned_state(issue, state)
    if outcome in _state._REPORTING_OUTCOMES:
        _report_settlement._settles_the_report(
            gh, spec, issue, state, WorkflowLabel.VALIDATING,
        )


def _resume_dev_on_validating_drift(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    parked: _models._AwaitingValidation | None = None,
) -> bool:
    """Resume the dev session when the issue's requirements drifted while it was
    under review.

    True when a drift was detected and this tick is over. False when there is no
    drift, or when the edit waits behind a reviewer round or the review cap's
    command (`_defer_validating_drift`): that stages the round it stood down
    for, and nothing about an edit it delivered to nobody.

    `parked` is the awaiting context a parked tick built first. Its frozen
    batch says what the park had already read, and a change to the live
    thread is measured by that.

    What the resume delivers is settled by `_finish_validating_drift`. A resume that came
    back held, a shutdown kill, and a launch the run circuit turned away each leave that
    delivery unsettled and the edit as unanswered as they found it.
    """
    new_hash = _engine_drift._detect_user_content_change(
        gh, issue, state,
        answered=None if parked is None else parked.batch.answered,
    )
    if new_hash is None:
        return False
    if _defer_validating_drift(state):
        # A standing claim may name the reply that bought the round, so it is kept.
        if not state.get(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND):
            state.set(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND, True)
        return False

    # Prepared ahead of the notice, so a refusal comes before anything is said
    # -- and a refusal held across ticks says nothing again.
    worktree = _dev_worktree._ensure_resume_worktree(spec, issue, state)
    _comments._post_issue_comment(
        gh, issue, state,
        ":pencil2: issue body changed; resuming dev session.",
    )
    run = _run_validating_drift(gh, spec, issue, state, worktree)
    state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    if _guards._ignore_if_never_invoked(issue, run.agent_result):
        return True
    if run.paused:
        return True
    _finish_validating_drift(gh, spec, issue, state, run)
    return True
