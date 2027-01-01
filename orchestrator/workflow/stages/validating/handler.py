# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One validating tick, in the order its questions have to be asked.

A claim `resolving_conflict` left standing is retired first. The terminals, an
unfinished squash, user-content drift, the awaiting-human route of a parked
tick, the report hold, and a verdict nobody disposed of are asked in that
order, each able to end the tick ahead of the reviewer round. What each answers
is in `docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import copy

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import handed_claim as _handed_claim
from orchestrator.workflow.engine import record_admission as _record_admission, terminals as _terminals
from orchestrator.workflow.stages.validating import (
    awaiting_resume as _awaiting_resume,
    collapse as _collapse,
    drift as _drift,
    models as _models,
    report_hold as _report_hold,
    review_resume as _review_resume,
    reviewer as _reviewer,
    state as _state,
)


def _ends_before_review(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    parked: _models._AwaitingValidation | None,
) -> bool:
    """Whether the awaiting-human route, the report hold, or a waiting verdict ended the tick.

    A parked tick asks the awaiting-human route alone, and False there is a park
    it cleared into this round, staged and not yet written. Any other asks the
    report hold, and behind it a verdict an earlier tick's reviewer returned.
    """
    if parked is not None:
        return _awaiting_resume._handle_validating_awaiting_human(parked) == _state._OUTCOME_RETURN
    if _report_hold._report_holds_the_review(gh, spec, issue, state):
        return True
    return _review_resume.resumes_a_returned_verdict(gh, spec, issue, state)


def _handle_validating(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    state = _record_admission.admitted_state(gh, issue)
    _handed_claim._retires_the_claim(gh, issue, state)
    # The comment as this tick read it, which the reading a reviewer round is
    # bound to is measured from: every road below stages its moves on `state`.
    read = copy.deepcopy(state.state_data)

    if _terminals._terminal_stops_the_tick(gh, spec, issue, state):
        return

    if _collapse._recovers_a_recorded_collapse(gh, spec, issue, state):
        return

    parked = (
        _models._AwaitingValidation.build(gh, spec, issue, state)
        if state.get(_pinned_keys.AWAITING_HUMAN) else None
    )
    if _drift._resume_dev_on_validating_drift(gh, spec, issue, state, parked):
        return

    if _ends_before_review(gh, spec, issue, state, parked) or (
        parked is not None and _review_resume.settles_a_bought_round(
            gh, issue, state, read, _report_hold._report_holds_the_review(gh, spec, issue, state),
        )
    ):
        return

    reviewer_run = _reviewer._run_reviewer_round(gh, spec, issue, state, read)
    if reviewer_run is None:
        return

    _reviewer._settles_what_bought_the_round(state, parked, reviewer_run)
    _reviewer._dispatch_reviewer_result(gh, spec, issue, state, reviewer_run)
