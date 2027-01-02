# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured requirements-drift resume on `validating` the recovery admitted, with no developer run.

Two roads leave one here (`dev_session/drift_road`): the body edit this
stage resumes the developer on (`drift`), and the reply it reads as the rest
of a drift resume -- over a park that edit left unanswered, or a report the
issue owes (`awaiting_resume`). Both are finished by the body edit's own
finishing helper (`drift._finish_validating_drift`), as their ticks would
have finished them, once what each settled around its run is staged from the
capture (`implementing/captured_drift.settled_resume`).

The two differ in the round each publication spends, and the records each froze
say which it is: the body edit froze the round this stage stood down for
beside the rest (`drift_road.STOOD_DOWN`) and lands on the next round, and a
reply did not and spends what its park owes
(`rounds._spends_for_an_owed_publication`). What the admission has already held
is in `docs/state-machine.md#pinned-state` ("The captured-completion
recovery").
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import captured_rereads as _rereads
from orchestrator.workflow.engine import completion_recovery_models as _recovery_models
from orchestrator.workflow.stages.implementing import captured_drift as _captured_drift
from orchestrator.workflow.stages.validating import drift as _drift, drift_models as _drift_models, rounds as _rounds


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Finish the admitted capture on the drift road it was taken on; True, since this tick is its."""
    rebuilt = _captured_drift.settled_resume(admitted)
    capture, state = admitted.capture, admitted.state
    body_edit = _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND in dict(capture.handoff.frozen)
    run = _drift_models._ValidatingDriftRun(
        worktree=Path(capture.run.worktree),
        agent_result=rebuilt,
        before_sha=capture.run.before_sha,
        paused=False,
        delivery=_captured_drift.frozen_reading(admitted),
        spends=None if body_edit else _rounds._spends_for_an_owed_publication(state),
    )
    with _rereads.rereads(admitted):
        _drift._finish_validating_drift(admitted.gh, admitted.spec, admitted.issue, state, run)
    return True
