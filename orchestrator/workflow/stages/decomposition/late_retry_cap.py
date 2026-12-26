# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The spent-budget park a late adjudication meets, and what lifts it.

A late adjudication's fresh spawn is charged to the per-issue retry budget
the other stages' fresh spawns share, and decided by `_consume_retry_slot` on
`workflow/engine/retry_ledger.py`; which attempts count is in
`docs/state-machine.md#per-tick-flow-workflowengineticktick` ("The retry
budget"). What is here is the half that decision deliberately does not own:
the park a refusal takes, the sentence it owes the thread, and the one reply
that buys another attempt.

Why the park is staged through this mode's own park owner, why nothing
supersedes it, and what a grant consumes are in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing` and
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What the humans
can still change while a candidate is frozen").

The hold itself -- the owed notice asked about before the thread is read,
the command looked for, the grant, the refusal recorded -- is the engine's
(`retry_hold`). What is here is this road's answers to it: the replies that
count and the reading beside them, what a grant spends and answers, the
generation write that lands it, and the second field a notice can be owed on.
"""
from __future__ import annotations

import logging
from functools import partial

from orchestrator.github.comments import filter_trusted
from orchestrator.workflow.engine import (
    retry_hold as _retry_hold,
    retry_ledger as _retry_ledger,
)
from orchestrator.workflow.stages.decomposition import (
    late_content as _late_content,
    late_issue_baseline as _late_issue_baseline,
    late_notice as _late_notice,
    late_owed_replies as _late_owed_replies,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_content_models import _LateContentSignal
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

log = logging.getLogger("orchestrator.workflow")

_DECOMPOSING_STAGE = "decomposing"

_LAST_ACTION_COMMENT_ID = "last_action_comment_id"


def _park_owns_the_tick(context: _LateContext) -> bool:
    """Whether a standing retry-cap park stops this adjudication where it is.

    The shared hold's question (`retry_hold.park_owns_the_tick`), asked with
    this road's answers. True is the whole tick: the caller returns having
    neither proved the frozen pair, reconciled the hold on the pull request,
    read what the humans have said since the candidate was frozen, nor reused
    a recorded answer. False means either that this issue is not parked on
    its budget at all, or that a human has just bought it another attempt,
    already durable.
    """
    return _retry_hold.park_owns_the_tick(
        context.gh, context.issue, context.state,
        _retry_hold.RetryHold(
            role="late adjudication",
            replies=partial(_trusted_replies, context),
            retire=partial(_retire_with_the_park, context),
            persist=partial(_late_park_state._persist, context),
            holding="its late adjudication",
            owes=partial(_owes_its_own_notice, context),
        ),
    )


def _charge_fresh_spawn(context: _LateContext) -> bool:
    """Gate the one fresh spawn a late adjudication makes, and park if refused.

    The decision is the shared gate's and nothing here re-derives it. What is
    here is what a refusal MEANS on this road: the issue is stopped, the stage
    that ran out is recorded so a later tick can tell this park from another
    stage's, and the sentence explaining it is staged beside the flag rather
    than assumed said.

    Reached only with no park standing -- the hold above is what makes that
    true -- so every refusal it takes is a fresh one, taken with an attempt
    the issue has genuinely run out of rather than with the one it was already
    stopped on.

    Nothing is written by the refusal itself. The park below is what writes,
    and it writes the generation this tick reached in the same breath, so the
    record and the reason the record stopped moving land together.
    """
    decision = _retry_ledger._consume_retry_slot(
        context.state, stage=_DECOMPOSING_STAGE,
    )
    if decision.allowed:
        return True
    log.info(
        "issue=#%d has no spawn budget left for its late adjudication; "
        "parking with the frozen candidate and its hold untouched",
        context.issue.number,
    )
    _late_parks._park_on_spent_budget(context, decision)
    return False


def _owes_its_own_notice(context: _LateContext) -> bool:
    """Whether this mode's own park owner still owes the thread its sentence.

    Asked beside the shared `retry_cap_notice`, since either owner can have
    taken a `retry_cap` park under this label; an obligation on either field
    holds the tick.
    """
    return _late_notice._owed_notice(context) is not None


def _retire_with_the_park(
    context: _LateContext, answered: list, reading: _LateContentSignal,
) -> None:
    """Spend the batch a grant was bought with, and answer the park.

    Mutates in memory only; the grant and the watermark that says which words
    bought it land in the one write `_late_park_state._persist` takes.
    """
    _spend(context, answered, reading)
    _late_parks._answer_park(context)


def _spend(
    context: _LateContext, answered: list, reading: _LateContentSignal,
) -> None:
    """Consume what the grant may, and leave the rest for what hands it on.

    A generation whose first late baseline is still to be taken takes it
    here. The reading is then consumed whole unless it drifted, withholds
    guidance, or is one the issue-wide baseline no longer reproduces; there
    the shared watermark moves alone, and for the last the words beside the
    command are still owed a whole quote.
    """
    through = max(reply.id for reply in answered)
    judged = reading
    retaken = _late_issue_baseline._retaken(
        context.state, context.generation, reading,
    )
    if retaken is not None:
        context.generation = retaken
        judged = _late_content._signal_of(
            reading.text, list(reading.read), context.state, retaken,
        )
    if not judged.baselined:
        covered = _late_issue_baseline._covered(
            context.state, context.generation, judged,
        )
        if covered is None:
            _late_park_state._mark_replies_read(context, through)
            _late_owed_replies._owe(context, judged.guidance)
            return
        context.generation = covered
        judged = _late_content._signal_of(
            reading.text, list(reading.read), context.state, covered,
        )
    if judged.withheld or judged.drifted:
        _late_park_state._mark_replies_read(context, through)
        return
    _late_park_state._consume_reading(context, judged)
    _late_owed_replies._owe(context, judged.guidance)


def _trusted_replies(
    context: _LateContext,
) -> tuple[list, _LateContentSignal | None]:
    """What trusted humans have said since this park consumed the thread.

    Reported beside the late content signal of the same reading. The title,
    the body, and the thread are read once and both answers are cut from that
    one read, so the requirements a grant records are the ones the command
    was found among: a comment landing after it reaches neither the batch the
    grant spends nor the baseline it writes. The whole reading is the read
    `read_or_hold` guards, signal included.
    """
    reading = _retry_hold.read_or_hold(
        context.issue, partial(_read_replies, context),
    )
    if reading is None:
        return [], None
    return reading


def _read_replies(
    context: _LateContext,
) -> tuple[list, _LateContentSignal]:
    """Take the one reading `_trusted_replies` answers from."""
    text = (context.issue.title or "", context.issue.body or "")
    read = list(context.issue.get_comments())
    thread = context.gh.comments_after(
        context.issue,
        context.state.get(_LAST_ACTION_COMMENT_ID),
        comments=read,
    )
    return filter_trusted(thread), _late_content._signal_of(
        text, read, context.state, context.generation,
    )
