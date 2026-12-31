# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading a drift resume, where a reply with no commit may be the answer.

The prompt invites the dev to say the existing work already satisfies the
edit, so that reply is an answer and not a park.

The disposition itself is the one every fix road shares (`fix_disposition`).
This owner declares the road a drift resume comes down (`_ROAD`) and records
whether the edit is still unanswered. Where each outcome leads is in
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards, report_delivery as _report_delivery
from orchestrator.workflow.stages.validating import (
    drift_reports as _drift_reports,
    fix_disposition as _disposition,
    models as _models,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# The routes whose park `validating` answers as the rest of the drift resume
# that took it -- its own, and `in_review`'s, which hands the park back there.
_CONTINUED_PAST_A_PARK = frozenset((WorkflowLabel.VALIDATING, WorkflowLabel.IN_REVIEW))

_ROAD = _disposition.FixRoad(
    _guards._ROUTE_DEV_DRIFT_RESUME,
    left="resume left committed work on the branch",
    earned_by="an edit to this issue",
    answers_an_edit=True,
)


def _records_an_open_drift(state: PinnedState, outcome: str, route: WorkflowLabel) -> None:
    """Record whether the edit that earned this resume is still unanswered.

    Only where a park actually STANDS, on a `route` whose park `validating`
    answers, because a reply is what the claim is for: a candidate the size gate
    handed to the adjudication parks nobody.

    An outcome that leaves no park standing drops the claim, and the fresh review budget a
    hand-back recorded goes with it -- save while the issue owes a report no record
    describes, for the reason in `docs/state-machine.md#pinned-state`.
    """
    if outcome == _state._OUTCOME_PARKED and state.get(_pinned_keys.AWAITING_HUMAN):
        if route in _CONTINUED_PAST_A_PARK:
            state.set(_state._OPEN_DRIFT, True)
        return
    answered = [_state._OPEN_DRIFT]
    if not _drift_reports._owes_an_unrecorded_report(state):
        answered.append(_report_delivery.OWED_ROUND_RESET)
    for claim in answered:
        if state.get(claim):
            state.set(claim, None)


def _post_user_content_change_result(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._DevFixRun,
) -> str:
    """Post-resume handling for a user-content-change dev resume.

    Returns one of:

    * ``"ack"`` -- the resume pushes nothing and its reply explicitly
      signaled acknowledgement via the `ACK: ...` marker
      `_build_user_content_change_prompt` asks for. The reply is posted on the
      issue as an FYI and nothing is parked.
    * ``"pushed"`` -- the head differs from the run's starting one and the push succeeded, OR this
      no-commit run found a committed-but-unpublished fix stranded on the
      branch and published it (the stranded-fix gate every fix road shares).
    * ``"reported"`` -- only where the caller named what the resume was
      `handed`: nothing is pushed and the run ended on a report outcome,
      which is recorded over a tree proved clean, pending its binding.
    * ``"parked"`` -- everything else: a timeout, say, a reply with nothing to
      publish and no `ACK:` marker, or a candidate the publication seam held. A
      shutdown-killed (interrupted) run also returns ``"parked"`` but WITHOUT
      setting any park flags or posting -- the run is ignored
      and a later tick may retry the resume.

    A caller naming `handed` also holds the run to the report contract: the
    report of a commit the head comparison attributes to this run is recorded
    before the gate, a stranded commit is not published without one, and whether
    the edit is still unanswered is recorded (`_records_an_open_drift`).
    """
    if _guards._ignore_if_interrupted(issue, run.agent_result):
        return _state._OUTCOME_PARKED
    outcome = _ROAD.disposes(gh, spec, issue, state, run)
    if run.handed is not None:
        _records_an_open_drift(state, outcome, run.handed.route)
    return outcome
