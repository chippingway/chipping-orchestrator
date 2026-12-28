# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One finished reply, read and recorded as the verdict it decided.

What is here is the reading, the bound a split is refused at, the record it
becomes, and the one sentence a question owes the issue.

The lineage bound is enforced here rather than in the parser, because it is a
property of the generation and not of the reply -- which also keeps a reply
the agent got wrong apart from a split the lineage forbids.

What this owner deliberately does NOT do is act on the verdict it recorded.
Restoring or superseding the held pull request, creating children, and pushing
an accepted candidate all belong to the steps the guard hands a verdict on to.
Why the record goes out before the owner read and anything said is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The owner read a
finished run has to pass").
"""
from __future__ import annotations

import logging

from orchestrator.workflow.late_split import events as _events
from orchestrator.workflow.late_split.models import LateVerdict
from orchestrator.workflow.stages.decomposition import (
    late_outcome as _late_outcome,
    late_owed_replies as _late_owed_replies,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
    late_reply as _late_reply,
    late_session as _late_session,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.decomposition.late_result_models import (
    _LateAdjudication,
    _LateAdjudicationRun,
    _LateDisposition,
)

log = logging.getLogger("orchestrator.workflow")

_UNPARSED_PARK = (
    "the late decomposer did not return a usable "
    "`orchestrator-late-manifest` block ({reason}), so nothing was decided "
    "about this issue's oversized committed candidate."
)

_QUESTION_PARK = ":mag: the late decomposer is asking ({category}): {asked}"

_UNRECORDABLE_PARK = (
    "the late decomposer decided something this issue's pinned state cannot "
    "hold -- a question, an explanation of what stopped a split, or a child "
    "manifest past the size one orchestrator comment may carry. Nothing was "
    "recorded and nothing was published, because half an outcome is not one. "
    "This oversized candidate needs a human to split it by hand."
)

# What a split proposed at the lineage bound is recorded as. The bound is a
# safety invariant, so the outcome is not the split the agent asked for; it is
# the categorized question the workflow now owes a human, recorded as one so a
# later tick asks the human rather than the agent.
_AT_BOUND_QUESTION = _LateAdjudication(
    verdict=LateVerdict.QUESTION,
    category=_events.LateVerdictCategory.LINEAGE_BOUND,
    question=(
        "the late decomposer proposed splitting this issue, but its lineage "
        "is already as deep as automatic splitting goes. It has to land as "
        "one change or be split by hand."
    ),
)


def _decide(
    context: _LateContext, last_message: str,
) -> _LateAdjudicationRun:
    """Read the reply, refuse a split the lineage forbids, and record it.

    The reply is read against THIS generation's ceiling, for the reason
    `late_reply._parse_late_reply` gives.
    """
    adjudication, parse_error = _late_reply._parse_late_reply(
        last_message, context.generation.threshold,
    )
    if adjudication is None:
        _late_parks._stage_park(
            context,
            _UNPARSED_PARK.format(reason=parse_error),
            reason=_late_park_state.PARK_UNPARSED,
        )
        _late_outcome._completed(context)
        return _late_outcome._finished(context, _LateDisposition.PARKED)
    if (
        adjudication.verdict == LateVerdict.SPLIT
        and not context.generation.may_split
    ):
        adjudication = _AT_BOUND_QUESTION
    return _recorded(context, adjudication)


def _recorded(
    context: _LateContext, adjudication: _LateAdjudication,
) -> _LateAdjudicationRun:
    """Stage one completed adjudication and attempt its write, then say what it decided.

    The write is attempted first and unconditionally; the returned run is what
    `late_outcome._finished` says it is.

    An outcome the record refuses to hold is the one case that never becomes
    an answer at all: nothing is staged for it, so acting on it would leave
    the issue decided in a way no later tick could see. It parks
    instead, and the park is staged BEFORE the write rather than after it, so
    the one write carries whichever of the two this run produced.

    Size is the only thing asked, and it is asked of the COMMENT.

    A kept outcome is also what repays the replies the run was quoted whole
    (`late_owed_replies`), in this same write.

    What it deliberately does NOT do is announce.
    """
    kept = _late_session._record_late_result(context.state, adjudication)
    if kept:
        _late_owed_replies._repaid(context)
    else:
        log.error(
            "issue=#%d the late outcome does not fit the pinned comment; "
            "refusing to record part of it",
            context.issue.number,
        )
        _late_parks._stage_park(
            context, _UNRECORDABLE_PARK, reason=_late_park_state.PARK_UNRECORDABLE,
        )
    _late_outcome._completed(context)
    _late_outcome._emit_verdict(context, adjudication)
    if not kept:
        return _late_outcome._finished(context, _LateDisposition.PARKED)
    return _late_outcome._finished(
        context, _LateDisposition.DECIDED, adjudication,
    )


def _announce(
    context: _LateContext, adjudication: _LateAdjudication,
) -> None:
    """Post the question this outcome owes the issue, if it owes one.

    Called past the owner guard rather than beside the record, so a question
    is never posted to a thread this tick could not prove is still open. The
    park it goes through is `late_parks._park`, so a caller has nothing left
    to write afterwards.

    Read off the adjudication rather than off the record, so what the issue
    is told is the question the adjudication carries: the agent's own, or
    `_AT_BOUND_QUESTION` where `_decide` refused a split. The two agree -- an outcome is
    refused rather than shortened -- but the announcement is not the record's
    to paraphrase.

    A verdict that asks nothing announces nothing, and a question the issue is
    already waiting on a human for is not repeated -- which is what a recorded
    question reaching this a second time relies on.
    """
    if not adjudication.question or _late_park_state._stands_parked(context):
        return
    _late_parks._park(
        context,
        _QUESTION_PARK.format(
            category=adjudication.category, asked=adjudication.question,
        ),
        reason=_late_park_state.PARK_QUESTION,
    )
