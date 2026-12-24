# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The spent-budget park a late adjudication meets, and what lifts it.

A late adjudication spends the same per-issue day of tokens every other agent
run does, so the gate in front of its fresh spawn is the shared one on
`workflow/engine/retry_budget.py`. What is here is the half that gate
deliberately does not own: the park a refusal takes, the sentence it owes the
thread, and the one reply that buys another attempt.

The park is staged through this mode's own park owner rather than through
the shared parking form beside the gate. That is not a preference: everything
a late tick holds is durable state under a live generation -- the frozen pair,
the phase the record reached, the hold standing on the pull request the
candidate is on, the locked run and whatever verdict it recorded -- and the
shared form writes pinned state itself, on its own schedule, with none of that
in hand. Staged here, the park rides the write the generation rides, and what
the thread is owed rides it too (`late_park_notice`), which is what gives this
refusal the same persist-before-effect delivery, failed-delivery retry, and
post-crash reconciliation every other late park has.

Nothing supersedes it. The parks a late attempt retires are the ones a retry
answers -- a hold that failed is reconciled again, a worktree that was gone is
back -- and a budget nobody has renewed is answered by neither. So the park is
asked at the top of the adjudication, ahead of the evidence probe, the hold,
and the content settlement, and while it stands the tick ends there having
written nothing, spawned nothing, and said nothing. What that keeps is
everything the issue arrived with: the generation and its frozen candidate,
the pull request still wearing the adjudication notice, the pinned run, the
recorded result, and the fingerprints the next content read is measured
against.

The one thing that lifts it is a trusted `/orchestrator continue`: the renewal
the notice itself asks for, and the only reading of a thread that means "spend
another attempt on this candidate". An edited body is not one -- drift is a
question about the requirements, and this park is a question about the
budget -- nor is "any update?", nor is an untrusted account's copy of the
command, since what it would buy is agent time on somebody else's word.

What one command buys is one attempt. The grant is durable before the spawn
and the spend is not, so a tick that dies -- or a run a mid-run `paused` or a
shutdown declines -- leaves the attempt where the human put it, unspent.

The command may arrive with words, and they are spent on the adjudicator the
grant buys: recorded as owed it a whole quote (`late_owed_replies`), since
that run reads the thread through a bounded excerpt of its tail and a gate
may stop it outright. So the grant consumes the reading it found the command
in whole -- the late fingerprints, the shared watermark, and the issue-wide
requirements baseline -- or the umbrella a split made over those words would
meet them as an edit on its first poll and orphan the children it was just
given. That holds on a generation whose first late baseline is still to be
taken as well: there is nothing yet to compare against, and the baseline the
content read would take next is the very reading consumed here. Two readings
move the shared watermark alone instead. One shows an edit under a baseline
that exists, which the content read has to park on and nothing has answered.
The other still withholds guidance a park's notice held back, which only a
developer is handed -- and with this park answered, the content read below
hands it to one.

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

    What runs AHEAD of this question is what is owed whether or not a park
    stands: the reconciliation of a notice already on the thread, the owner
    read the generation still records, and the redelivery of a sentence a
    refused comment stranded. The last of those is what says what THIS park is
    for, which is why the park is not asked before it.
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

    Asked beside the shared `retry_cap_notice`, because a `retry_cap` park
    under this label can have been taken by either owner. This mode's own
    park records the sentence on `late_park_notice`; one the shared parking
    form took before an issue entered the size gate -- or before this owner
    existed -- records it on `retry_cap_notice`, and that one is said by the
    stage-entry replay rather than by the redelivery above. The replay stands
    down for exactly one reason, a thread it could not read, and this owner is
    the very next step: reading only its own field there would find the park
    explained, take a second read that may well succeed where the first
    failed, and buy an adjudication with words written before the question was
    ever asked. So an obligation on either field holds the tick, and whichever
    owner owes it says it on a later one.
    """
    return _late_notice._owed_notice(context) is not None


def _retire_with_the_park(
    context: _LateContext, answered: list, reading: _LateContentSignal,
) -> None:
    """Spend the batch a grant was bought with, and answer the park.

    The command is looked for across the whole unread batch rather than in one
    comment of it, and the comment carrying it may carry words too: a decision
    that arrives with an explanation is still the decision, and the
    explanation reaches the fresh adjudicator through the late prompt's own
    comment context.

    A grant consumes the batch it was read out of, up to the last TRUSTED
    comment, exactly as every other reply this mode acts on does -- and
    through the shared watermark, so the comments this park spent are not
    handed to the content read below as fresh guidance or to the later
    validating -> in_review handoff as fresh PR feedback. What is left
    unconsumed is an outsider's, which the next tick filters out again.

    The words the batch carries are spent as requirements too, on the
    adjudicator the grant buys -- which is why the reading is consumed whole, the requirements baseline included,
    unbaselined or not -- and why the words are recorded as owed a whole
    quote beside it: the adjudicator reads a bounded excerpt of the thread's
    tail, and a long reply spent on it would otherwise be read only in part,
    or by nobody if a gate stops the run. A reading that shows the
    requirements moved under a baseline is not consumed: the content read
    below parks on that edit, and rebaselining here would swallow it, so the
    shared watermark moves alone and the words beside the command join the
    withheld guidance whoever answers that park is handed. Nor is one that
    still withholds guidance: those words are the developer's, so they stay
    for the content read below, which with this park answered hands them on.

    No session is retired with the park, and that is this road's own answer
    rather than an omission. The record a late run is started under drops the
    pinned session for every run that is not continuing a question the human
    has answered, and it is written before the spawn -- so the attempt this
    buys already opens the fresh conversation the budget refused.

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
    here, over what the issue-wide baseline already covers
    (`late_issue_baseline`): the reading is then judged the way a baselined
    one is, so a comment past that point is withheld rather than folded. One
    no part of which the issue-wide baseline reproduces has moved since it
    was settled -- the title, the body, or a comment it covered -- and the
    grant takes no baseline over it: the shared watermark moves past the
    command, the words beside it are owed a whole quote, and the content read
    below parks on the move as drift. A baseline taken over the whole thread
    before baselines were bounded gives up what it counts first, the way the
    content read has it do, so the grant never records as read a comment that
    baseline counted and no stage consumed.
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
