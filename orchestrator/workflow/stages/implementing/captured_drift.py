# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured requirements-drift resume the dispatcher's recovery admitted, with no developer run.

`recovers` is `implementing`'s owner; every stage's drift owner stages its run
through `settled_resume`, and `frozen_reading` is what a disposition that
settles a reading is handed. What each hands on, withdraws, or holds is
`docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.agents.models import AgentResult
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import captured_rereads as _rereads
from orchestrator.workflow.engine import (
    completion_recovery_models as _recovery_models,
    delivery_records as _delivery_records,
    prompt_delivery as _prompt_delivery,
    report_consumed_values as _consumed,
)
from orchestrator.workflow.stages.implementing import (
    captured_completion as _captured_completion,
    drift_disposition as _drift_disposition,
)
from orchestrator.workflow.stages.implementing.drift_models import _ImplementingDriftRun


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Answer an admitted implementing drift capture on the stage's own disposition; True, since this tick is its."""
    rebuilt = settled_resume(admitted)
    capture, state = admitted.capture, admitted.state
    run = capture.run
    state.set(_pinned_keys.BRANCH, run.branch)
    drift = _ImplementingDriftRun(
        worktree=Path(run.worktree),
        agent_result=rebuilt,
        before_sha=run.before_sha,
        paused=False,
        committed=run.source_sha != run.before_sha,
        delivery=frozen_reading(admitted),
    )
    with _rereads.rereads(admitted):
        _drift_disposition._dispose_implementing_drift(admitted.gh, admitted.spec, admitted.issue, state, drift)
    return True


def settled_resume(admitted: _recovery_models.AdmittedCompletion) -> AgentResult:
    """Stage what the drift resume's own tick settled around its run, from the capture alone; the result rebuilt.

    Staged on the admitted reading, for the disposition behind it: the
    session as the run's own tick would have settled it, the park flag the
    resume takes down, the watermarks its road froze, and the agent action.
    """
    handoff, state = admitted.capture.handoff, admitted.state
    rebuilt = _captured_completion.settled_run(admitted, "drift resume", f" on {handoff.origin!r}")
    state.set(_pinned_keys.AWAITING_HUMAN, False)
    _consumed.advance_consumed(state, handoff.watermarks)
    return rebuilt


def frozen_reading(admitted: _recovery_models.AdmittedCompletion) -> _delivery_records.PromptDeliverySnapshot:
    """The frozen reading the run was handed, reduced to its requirements revision, as a disposition settles it.

    It names no comment, so its settlement records that revision as the
    baseline and moves no watermark, and the carry a disposition takes over
    it vouches for no comment the capture did not keep.
    """
    return _prompt_delivery.create_prompt_delivery_snapshot(
        entries=(),
        requirements_revision=admitted.capture.handoff.requirements_revision,
        rendered_text="",
        state=admitted.state,
    )
