# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured fix round the dispatcher's recovery admitted, with no developer run.

Three rounds come here, told apart by the handoff each froze: the direct round
of a reviewer's change request, the resume of that round's park, and the resume
answering a pull request's human feedback. The last two are finished on the
resume's own roads (`resume._finishes_the_run`), what the run was handed read
off the capture and never off a second reading of the thread.

What each round is held to first, what its settlement moves, and what retires or
holds its capture are in `docs/state-machine.md#pinned-state` ("The
captured-completion recovery").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_effect as _effect,
    completion_recovery_models as _recovery_models,
    completion_routes as _routes,
)
from orchestrator.workflow.stages.fixing import (
    models as _models,
    reporting as _reporting,
    resume as _resume,
)
from orchestrator.workflow.stages.implementing import (
    captured_completion as _captured_completion,
    late_gate_models as _late_gate_models,
)
from orchestrator.workflow.stages.validating import captured_fix as _captured_fix

log = logging.getLogger("orchestrator.workflow")


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Finish the admitted capture on the round it was taken on; True, since this tick is its.

    The direct round of a change request is `validating/captured_fix`'s to
    finish; the other two are finished here once the round still stands behind
    the pull request this owner fetches (`_still_stands`).
    """
    handoff = admitted.capture.handoff
    if _pinned_keys.REVIEW_RETURNED_VERDICT in dict(handoff.frozen):
        return _captured_fix.recovers(admitted)
    feedback_round = handoff.route is _routes.CompletionRoute.PR_FEEDBACK
    context = _context(admitted)
    if context is None or not _still_stands(admitted, feedback_round=feedback_round):
        return True
    _resume._finishes_the_run(
        context, _settled_run(admitted), handoff.watermarks, _owed(handoff.spends), routed=feedback_round,
    )
    return True


def _still_stands(admitted: _recovery_models.AdmittedCompletion, *, feedback_round: bool) -> bool:
    """Whether the round the capture answers still stands, read behind this owner's own fetch; else the tick ends.

    A parked round's resume re-reads its reviewed subject
    (`validating/captured_fix.subject_stands`). A feedback round has no
    subject, so its admission's readings are taken again here
    (`completion_effect.admitted_again`), behind the pull request `_context`
    fetched. Anything but APPLICABLE holds the capture with nothing staged or
    written, never retiring it: that is the next dispatch's admission's to do.
    """
    if not feedback_round:
        return _captured_fix.subject_stands(admitted)
    again = _effect.admitted_again(admitted)
    if again.standing is _recovery_models.Standing.APPLICABLE:
        return True
    log.warning(
        "issue=#%d moved while its captured feedback round's pull request was fetched (%s: %s); holding "
        "the tick with nothing written",
        admitted.issue.number, again.standing, again.reason,
    )
    return False


def _settled_run(admitted: _recovery_models.AdmittedCompletion) -> _models._FixingResumeRun:
    """The run the resume's roads are handed, rebuilt from the capture, beside what its own tick settled around it.

    Staged on the admitted reading, for those roads' writes to carry: the
    session and the agent action (`captured_completion.settled_run`), the park
    it answered taken down, and the baseline moved to the fingerprint it was
    handed.
    """
    capture, state = admitted.capture, admitted.state
    handoff = capture.handoff
    rebuilt = _captured_completion.settled_run(admitted, "resume", f" on the {handoff.route} road")
    state.clear_park()
    state.set(_pinned_keys.USER_CONTENT_HASH, handoff.requirements_revision)
    return _models._FixingResumeRun(
        worktree=Path(capture.run.worktree),
        dev_result=rebuilt,
        paused=False,
        before_sha=capture.run.before_sha,
        after_sha=capture.run.source_sha,
        reported=True,
        requirements_revision=handoff.requirements_revision,
    )


def _context(admitted: _recovery_models.AdmittedCompletion) -> _models._FixingContext | None:
    """The fixing tick's handles over the admitted reading, its pull request fetched; None where it would not read."""
    try:
        pull_request = admitted.gh.get_pr(int(admitted.state.get(_pinned_keys.PR_NUMBER)))
    except Exception:  # noqa: BLE001 - a pull request nobody could fetch holds the capture, never invalidates it
        log.warning(
            "issue=#%d could not fetch the pull request its captured resume is finished on; holding the tick",
            admitted.issue.number,
        )
        return None
    return _models._FixingContext(admitted.gh, admitted.spec, admitted.issue, admitted.state, pull_request)


def _owed(spends: tuple) -> _late_gate_models._Spends:
    """The round settlement the route owes, as the resume froze it, without the settled-round mark frozen beside it."""
    return _late_gate_models._Spends(fields=tuple(
        pair for pair in spends if pair not in _reporting._SETTLES_THE_ROUND
    ))
