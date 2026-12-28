# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The decisions that take, stage, retire, or answer a late park.

A pre-run park stages its claim, commits it through ``late_park_state``, and
then asks ``late_park_delivery`` to say what is owed. A post-run caller stages
the same claim with its result but releases it only after its owner guard.
Keeping these calls ordered protects the result when a comment fails without
making delivery recovery another park decision.

A fresh attempt retires only the reasons it can answer. A human's answer
clears its own park and any notice that park still owed; neither path may
silently dismiss the other reasons that require a human decision. The one
park a run takes down unanswered is a verdict's whose record no longer holds
that verdict whole, since nothing is left for a human to decide on.

Which parks a fresh attempt retires, and why a repeat is suppressed only while
unchanged, is in `docs/state-machine.md#pinned-state` ("The late run").
"""
from __future__ import annotations

import logging

from orchestrator.workflow.engine import (
    retry_park_state as _retry_park_state,
    retry_values as _retry_values,
)
from orchestrator.workflow.stages.decomposition import (
    late_notice as _late_notice,
    late_park_delivery as _late_park_delivery,
    late_park_state as _late_park_state,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext, _StagedPark

log = logging.getLogger("orchestrator.workflow")


def _park(context: _LateContext, message: str, *, reason: str) -> None:
    """Hand the issue back to a human now, in one attempted write of everything staged.

    The write's answer is not checked (`late_park_state._persist`); the
    notice is released behind it either way.

    The two halves below run back to back, which is what every exit taken
    BEFORE a run reaches for: nothing has been paid for yet, so there is no
    result a refused comment could take down with it and no owner read between
    the write and the notice.
    """
    _stage_park(context, message, reason=reason)
    _late_park_state._persist(context)
    _late_park_delivery._release_staged_park(context)


def _park_on_spent_budget(
    context: _LateContext, decision: _retry_values.RetryDecision,
) -> None:
    """Stop this adjudication on a per-issue budget it cannot spend.

    The stage that ran out goes down beside the flag, unabbreviated by this
    mode.

    What the park says is the gate's own sentence rather than a late-mode
    rewording of it. A human reading it is owed the bound the refusal was
    made on and the window it was made in, and an operator comparing two
    parked issues is owed the same words on both.
    """
    context.state.set(_retry_values.RETRY_CAP_STAGE, decision.stage)
    _park(
        context,
        _retry_park_state._cap_message(decision),
        reason=_late_park_state.PARK_RETRY_CAP,
    )


def _stage_park(context: _LateContext, message: str, *, reason: str) -> None:
    """Record the park in memory and hold its notice for the caller.

    A park already standing for this same reason is written but not announced
    again; that is decided HERE, before the flags it reads are overwritten.

    Nothing is said, and the sentence is recorded as owed rather than assumed
    delivered.
    """
    repeated = _late_park_state._stands_already(context, reason)
    context.state.set(_late_park_state._AWAITING_HUMAN, True)
    context.state.set(_late_park_state._PARK_REASON, reason)
    if repeated:
        log.info(
            "issue=#%d is already parked as %s; not repeating the notice",
            context.issue.number, reason,
        )
        return
    context.staged_park = _StagedPark(message=message, reason=reason)
    _late_notice._owe_notice(context, context.staged_park)


def _stage_unsuperseded_park(context: _LateContext) -> None:
    """Stage what a park explains for the caller to say, if nothing else ever will; nothing where something will.

    Asked of what an earlier tick left owed as well as of what this one
    staged, because the two are the same obligation: a notice a refused
    comment stranded is exactly a sentence nothing else will ever say.

    Staged rather than said, and a superseded one taken off the tick.
    """
    staged = context.staged_park or _late_notice._owed_notice(context)
    if staged is not None and staged.reason in _late_park_state._SUPERSEDED_PARKS:
        staged = None
    context.staged_park = staged


def _retire_park(context: _LateContext) -> bool:
    """Clear a late park this attempt has already answered.

    Only this mode's own parks, and only the ones an attempt answers. A park
    another stage left is not this one's to retire, and the question park is
    not stale: nothing here has answered it.

    Returns whether anything was retired. The write belongs to the caller,
    as it does for every other state this mode stages, and the caller that
    stages nothing else has to know it now owes one. What was retired is kept
    on the tick, so a park re-taken for the same reason is recognized as the
    one already announced rather than announced again -- and a park whose
    notice was never said is deliberately NOT kept, because "already
    announced" is the one thing it is not.

    The obligation goes with the park. Retiring one whose sentence is still
    owed is what makes it moot: the step it named has been reconciled, so
    what the sentence describes is over.
    """
    standing = context.state.get(_late_park_state._PARK_REASON)
    if standing not in _late_park_state._SUPERSEDED_PARKS:
        return False
    if _late_notice._owed_notice(context) is None:
        context.retired_park = standing
    _late_notice._notice_settled(context)
    context.state.set(_late_park_state._AWAITING_HUMAN, False)
    context.state.set(_late_park_state._PARK_REASON, None)
    return True


def _answer_park(context: _LateContext) -> None:
    """Clear the park a human has now answered.

    The counterpart to `_retire_park` for the parks no retry supersedes. Those
    stand until somebody says something, so what clears them is an answer
    rather than another attempt -- and the caller that took the answer is the
    only thing that knows one arrived.

    Deliberately NOT remembered on the tick the way a retirement is: whatever
    it parks on next is news. The write belongs to the caller.

    A sentence this park still owed is dropped with it. The human has spoken,
    which is more than being told what to speak about, and telling them now
    what the issue was waiting on would ask them for something they have
    already given.
    """
    _late_notice._notice_settled(context)
    context.state.set(_late_park_state._AWAITING_HUMAN, False)
    context.state.set(_late_park_state._PARK_REASON, None)


def _retire_outlived_park(context: _LateContext) -> None:
    """Take down a verdict's park whose record no longer answers as that verdict.

    It comes down as a human's answer takes it down, with any sentence it
    still owed. The write is whichever one the tick makes next.
    """
    standing = context.state.get(_late_park_state._PARK_REASON)
    if not _late_park_state._stands_for(context, standing):
        return
    if not _late_notice._outlived_verdict(context, standing):
        return
    log.info(
        "issue=#%d stands on a %s park its record no longer answers; taking "
        "it down ahead of the adjudication that replaces it",
        context.issue.number, standing,
    )
    _answer_park(context)
