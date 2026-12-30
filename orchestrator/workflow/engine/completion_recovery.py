# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Decide, ahead of every stage handler, what a pending captured completion is owed.

A capture (`developer_completion`) is answered as its admission reads it
(`completion_effect`), save where a close that admission read is its road's to
answer (`completion_closes`): an APPLICABLE one is handed to the owner of the road it
was taken on (`ROUTE_OWNERS`), an INVALID one ends the tick on an attempt to
retire it (`_invalidates`), UNCERTAIN and DAMAGED
ones hold the tick with nothing written, and a WAITING one leaves the stage to
run. This owner publishes nothing, charges no run, clears no standing park, and
grants no invocation.

Why it is asked ahead of every handler, what each road's owner finishes, and
why a retirement ends the tick are "The captured-completion recovery" at
`docs/state-machine.md#pinned-state`.
"""
from __future__ import annotations

import importlib
import logging
from collections.abc import Mapping
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.labels import hard_skip_control_label
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    completion_checkpoint as _checkpoint,
    completion_closes as _closes,
    completion_effect as _effect,
    completion_records as _records,
    completion_recovery_models as _models,
    completion_routes as _routes,
    completion_state as _state,
    stage_targets as _stage_targets,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The owner each road's admitted handoff is given to, as the defining module
# and the function taking the one `AdmittedCompletion` and answering whether
# the tick stops -- resolved when called, as every owner `stage_targets` names
# is.
_FINISHES = "recovers"

_IMPLEMENTING_OWNER = (_stage_targets._IMPLEMENTING_CAPTURE_OWNER, _FINISHES)

_FIXING_OWNER = (_stage_targets._FIXING_CAPTURE_OWNER, _FINISHES)

ROUTE_OWNERS: Mapping[_routes.CompletionRoute, tuple[str, str]] = MappingProxyType({
    _routes.CompletionRoute.IMPLEMENTATION: _IMPLEMENTING_OWNER,
    _routes.CompletionRoute.RESUME: _IMPLEMENTING_OWNER,
    _routes.CompletionRoute.REQUESTED_CHANGES: _FIXING_OWNER,
    _routes.CompletionRoute.PR_FEEDBACK: _FIXING_OWNER,
    _routes.CompletionRoute.REQUIREMENTS_DRIFT: (__name__, "finishes_a_drift"),
    _routes.CompletionRoute.REPORT_REFRESH: (_stage_targets._VALIDATING_REFRESH_CAPTURE_OWNER, _FINISHES),
    _routes.CompletionRoute.LATE_REVISION: (_stage_targets._LATE_REVISION_CAPTURE_OWNER, _FINISHES),
})

# A requirements-drift resume is finished by the stage it reported under,
# each through its own drift disposition, so its owner is told by the label
# the capture was taken on (`finishes_a_drift`) rather than by the road alone.
DRIFT_OWNERS: Mapping[WorkflowLabel, tuple[str, str]] = MappingProxyType({
    WorkflowLabel.IMPLEMENTING: (_stage_targets._IMPLEMENTING_DRIFT_CAPTURE_OWNER, _FINISHES),
    WorkflowLabel.VALIDATING: (_stage_targets._VALIDATING_DRIFT_CAPTURE_OWNER, _FINISHES),
    WorkflowLabel.IN_REVIEW: (_stage_targets._IN_REVIEW_DRIFT_CAPTURE_OWNER, _FINISHES),
    WorkflowLabel.RESOLVING_CONFLICT: (_stage_targets._CONFLICT_DRIFT_CAPTURE_OWNER, _FINISHES),
})


def capture_holds_the_tick(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    label: WorkflowLabel | None,
    state: PinnedState,
) -> bool:
    """Whether the pending capture `state` carries stops this tick, its decision's effect made.

    False wherever the issue carries no capture, or a resolved one, and under
    an operator's hard-skip; a capture nothing can read is decided as one
    (`completion_admission`), and so held. On a road whose cycle a close of
    the issue ends, a close any of the decision's fetches read is that road's
    close owner's to answer instead (`completion_closes`), whatever the decision.
    """
    unheld = _state.carries(state) and hard_skip_control_label(issue) is None
    if not unheld or isinstance(_state.read(state), _records.ResolvedCapture):
        return False
    watched = _closes.watching(gh, issue, state)
    decision = _effect.decided(watched, spec, issue, label, state)
    if _closes.ended(watched, spec, issue, state):
        return True
    return _answered(gh, issue, label, state, decision)


def _answered(
    gh: GitHubClient,
    issue: Issue,
    label: WorkflowLabel | None,
    state: PinnedState,
    decision: _models.Decision,
) -> bool:
    """Make the effect `decision` names for the pending capture `state` carries; whether the tick stops."""
    if decision.standing is _models.Standing.WAITING:
        log.info(
            "issue=#%d carries a captured completion and %s; leaving it captured for the %r stage",
            issue.number, decision.reason, label,
        )
        return False
    if decision.standing is _models.Standing.INVALID:
        _invalidates(gh, issue, state, decision.reason)
        return True
    if decision.admitted is not None:
        return _hands_on(decision.admitted)
    log.warning(
        "issue=#%d carries a captured completion it cannot decide on (%s: %s); holding the %r "
        "handler with nothing written so it neither loses nor repeats that work",
        issue.number, decision.standing, decision.reason, label,
    )
    return True


def _invalidates(gh: GitHubClient, issue: Issue, state: PinnedState, reason: _models.Reason | None) -> None:
    """Retire a capture its readings proved stale, and log how that went.

    The tick stops behind it whether it landed or not.
    """
    capture = _state.read(state)
    retired = _checkpoint.retire(
        gh, issue, state, capture.invocation, _records.RetirementReason.INVALIDATED,
    )
    if retired.settled:
        log.info(
            "issue=#%d retired the captured completion of agent invocation %d/%s (%s); nothing of it is "
            "published, and the stage runs on the next tick over the issue as it then reads",
            issue.number, capture.invocation.ordinal, capture.invocation.nonce, reason,
        )
        return
    log.warning(
        "issue=#%d could not retire the captured completion of agent invocation %d/%s (%s: %s); "
        "holding the tick for a later reading",
        issue.number, capture.invocation.ordinal, capture.invocation.nonce, reason,
        retired.refusal or retired.status,
    )


def _hands_on(admitted: _models.AdmittedCompletion) -> bool:
    """Hand an applicable capture to its road's owner, or hold the tick where no owner takes it."""
    route = admitted.capture.handoff.route
    target = ROUTE_OWNERS.get(route)
    if target is None:
        log.warning(
            "issue=#%d carries an applicable captured completion on the %s road, which no owner "
            "takes; holding the %r handler so it does not run the work again",
            admitted.issue.number, route, admitted.label,
        )
        return True
    return _finished_by(target, admitted)


def finishes_a_drift(admitted: _models.AdmittedCompletion) -> bool:
    """Hand an applicable requirements-drift capture to the stage it reported under; whether the tick stops.

    Every label that road's contract records a report under has an owner
    (`DRIFT_OWNERS`), and a capture its contract refuses never reads back
    as one, so the label always names one.
    """
    return _finished_by(DRIFT_OWNERS[admitted.capture.handoff.origin], admitted)


def _finished_by(target: tuple[str, str], admitted: _models.AdmittedCompletion) -> bool:
    """Resolve the owner `target` names when called and hand it `admitted`; whether the tick stops."""
    owner_module, owner_name = target
    owner = getattr(importlib.import_module(owner_module), owner_name)
    return bool(owner(admitted))
