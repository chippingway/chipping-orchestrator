# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured requirements-drift resume on `resolving_conflict` the recovery admitted, with no developer run.

Two of this stage's resumes leave one here (`dev_session/drift_road`): the
body edit that lands while the pull request is being rebased, and the reply
that answers a park over a report still owed.
Each is finished by the road both share (`resume_reports._disposes`), as its
own tick would have finished it, once what that tick settled around the run
is staged from the capture (`implementing/captured_drift.settled_resume`).
The lease is the one the run's caller named, which its road froze as the
head the run began on. Which captures are admitted, and what holds one, is in
`docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.workflow.dev_session import captured_rereads as _rereads
from orchestrator.workflow.engine import completion_recovery_models as _recovery_models
from orchestrator.workflow.stages.conflicts import models as _models, resume_reports as _resume_reports
from orchestrator.workflow.stages.implementing import captured_drift as _captured_drift


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Finish the admitted capture on the road its resume shares; True, since this tick is its."""
    rebuilt = _captured_drift.settled_resume(admitted)
    capture = admitted.capture
    lease = capture.run.before_sha
    with _rereads.rereads(admitted):
        _resume_reports._disposes(
            _models._ConflictContext(admitted.gh, admitted.spec, admitted.issue, admitted.state),
            _models._ConflictResumeRun(worktree=Path(capture.run.worktree), dev_result=rebuilt, paused=False),
            lease,
            capture.handoff.requirements_revision,
            lease,
        )
    return True
