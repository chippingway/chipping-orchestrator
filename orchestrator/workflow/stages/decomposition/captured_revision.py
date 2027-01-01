# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish a captured late developer revision the dispatcher's recovery admitted, with no developer run.

What the reconciliation writes goes out inside `captured_revision_closes.rereading`,
over the guarded client `captured_revision_guards.committing` makes.

What the admission held the capture to, what is asked again here, and what each
end of the reconciliation writes are in `docs/state-machine.md#pinned-state`
("The captured-completion recovery").
"""
from __future__ import annotations

import logging
from functools import partial
from pathlib import Path

from orchestrator.workflow.engine import completion_recovery_models as _recovery_models
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    captured_revision_closes as _closes,
    captured_revision_guards as _guards,
    late_content as _late_content,
    late_parks as _late_parks,
    late_revision as _late_revision,
    late_revision_obligations as _late_obligations,
    late_revision_reconciliation as _late_reconciliation,
    late_revision_road as _road,
)
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSignal
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import captured_completion as _captured_completion

log = logging.getLogger("orchestrator.workflow")


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Finish the admitted revision, unless a latched close stops it first; True either way.

    Where the reading the run was handed cannot be taken again, the tick is held
    with nothing written. A candidate a split already acted on is parked over
    instead (`late_revision_obligations`).
    """
    admitted = _closes.seeing(admitted)
    context = _LateContext(
        gh=_guards.committing(admitted), spec=admitted.spec, issue=admitted.issue, state=admitted.state,
        generation=_late_state.read_late_generation(admitted.state),
        owner_holds=partial(_guards.holds, admitted),
    )
    if _closes.stops(context):
        return True
    signal = _handed_reading(admitted, context)
    if signal is None:
        log.warning(
            "issue=#%d could not read again the guidance its captured late revision was handed, as it was "
            "handed; holding the tick with nothing written",
            admitted.issue.number,
        )
        return True
    rebuilt = _captured_completion.settled_run(admitted, "late revision")
    with _closes.rereading(admitted, context):
        if _late_obligations._stranded_by_effects(context, rebuilt) is None:
            _late_parks._answer_park(context)
            repays = _late_revision._read_by(context, signal, rebuilt)
            _late_reconciliation._reconcile_revised_candidate(
                context, Path(admitted.capture.run.worktree), rebuilt, repays=repays,
            )
    return True


def _handed_reading(admitted: _recovery_models.AdmittedCompletion, context: _LateContext) -> _LateContentSignal | None:
    """The reading the revision was handed, taken again off the thread cut where it counted; None where it cannot be.

    Read under the generation the admission held to its launch. It is the
    reading only where it hashes to the requirements the run was handed.
    """
    issue = admitted.issue
    cut = _thread_through(issue, _road.read_through(admitted.capture))
    if cut is None:
        return None
    text = (issue.title or "", issue.body or "")
    signal = _late_content._signal_of(text, cut, context.state, context.generation)
    if signal.requirements_hash != admitted.capture.handoff.requirements_revision:
        return None
    return signal.delivered()


def _thread_through(issue, through: int | None) -> list | None:
    """The thread as one read of it, cut to what a reading counting up to `through` saw; None where it cannot be."""
    if through is None:
        return None
    try:
        read = list(issue.get_comments())
    except Exception:  # noqa: BLE001 - a thread nobody could read holds the capture, never consumes or retires it
        return None
    return [issue_comment for issue_comment in read if _counted_within(issue_comment, through)]


def _counted_within(issue_comment, through: int) -> bool:
    """Whether the launch's reading could have seen `issue_comment`: numbered up to `through`, or not comparably."""
    number = getattr(issue_comment, "id", None)
    return not isinstance(number, int) or number <= through
