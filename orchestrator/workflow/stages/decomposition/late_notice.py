# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Durable late-park notices, bounded explanation rendering, and receipt reads.

A notice is owed only while its reason still names the standing park. The
recorded explanation is inserted at delivery time, fenced when it fits and
escaped or visibly cut only when required by the comment budget. A receipt
counts only on a comment `github.comments.authored_by_us` attributes to this
orchestrator, which on a client with no authenticated login is any comment
carrying the sentence. The obligation's contract
is in `docs/state-machine.md#pinned-state` (`late_park_notice`).
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from orchestrator.github.comments import authored_by_us
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY, pinned_state_body
from orchestrator.workflow.late_split.models import LateVerdict
from orchestrator.workflow.stages.decomposition import (
    late_notice_fences as _notice_fences,
    late_result_payloads as _late_result_payloads,
    late_run_reading as _late_run_reading,
    late_session as _late_session,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext, _StagedPark

log = logging.getLogger("orchestrator.workflow")

# The notice a park recorded here has still to say out loud. Spelled with the
# mode's own prefix because it is this mode's obligation: another stage's park
# is not one this owner may speak for.
PARK_NOTICE = "late_park_notice"

# What a notice writes where it means the explanation the record already
# holds.
#
# Named rather than searched for: the wording puts it where the explanation
# goes, because a short explanation is a substring of the sentence around it
# and a search would find the wrong one.
RECORDED_EXPLANATION = "{{orchestrator-late-explanation}}"

# What OPENS an HTML comment on a thread, and how it is written where the
# quote carrying it is not blocked off.
#
# The escape is a backslash, which is one character and the cheapest markdown
# has: what follows the `<` is then an escaped `!` rather than the opener's
# own, so no HTML comment is recognized and the four characters render exactly
# as the agent wrote them.
_COMMENT_OPEN = "<!--"

_ESCAPED_COMMENT_OPEN = r"<\!--"

# What a human is told where no rendering of an explanation fits one comment.
_CUT_QUOTE = "\n\n(cut: no rendering of the whole explanation fits one comment)"

# The one park whose sentence names that record. Spelled here rather than
# imported for the reason `_PARK_REASON` below is: reaching back into the
# owner that stages parks would make this leaf part of the cycle it sits
# under.
_NAMES_THE_EXPLANATION = "late_single_decision"

# The parks that wait on a human deciding about one recorded verdict, each
# beside the verdict it waits on: a `single` a human may authorize, and a
# `question` a human may answer. Spelled here for the reason the one above is.
_VERDICT_PARKS = MappingProxyType({
    _NAMES_THE_EXPLANATION: LateVerdict.SINGLE,
    "late_question": LateVerdict.QUESTION,
})

# The shared park flag this field is the missing half of. Spelled here rather
# than imported for the reason its neighbours spell it.
_PARK_REASON = "park_reason"

# The consumed-comment watermark a park's own mention ratchets, and only ever
# on a write that landed. That is what makes it the right window to look for
# an undelivered notice in.
_LAST_ACTION_COMMENT_ID = "last_action_comment_id"

_REASON = "reason"

_MESSAGE = "message"


def _owed_notice(context: _LateContext) -> _StagedPark | None:
    """The sentence this issue's standing park has still to say, if any.

    Read back as the same staged park the release takes, so a notice owed by
    an earlier tick and one staged by this tick are the same thing to
    everything downstream -- the obligation as it is stored, marker and all.
    Rendering it is the delivering step's own, and asked exactly once there,
    because a sentence expanded twice is not the sentence that was posted.

    Matched against the reason the issue is actually parked for.
    """
    owed = context.state.get(PARK_NOTICE)
    if not isinstance(owed, dict):
        return None
    reason = owed.get(_REASON)
    if not reason or reason != context.state.get(_PARK_REASON):
        return None
    message = owed.get(_MESSAGE)
    if not isinstance(message, str) or not message:
        return None
    return _StagedPark(message=message, reason=reason)


def _outlived_verdict(context: _LateContext, reason: str | None) -> bool:
    """Whether a park of this reason waits on a verdict its record no longer holds whole.

    Only the two parks a human decides a recorded verdict through can outlive
    it. Either one standing over a record that no longer answers as that
    verdict -- the verdict gone, a `single` with no explanation, a `question`
    with no sentence -- waits on a decision nobody can be shown, so its
    sentence is not said (`_filled`) and the park itself comes down ahead of
    the run that record buys (`late_execution`). One reading for both, so a
    notice is never said for a park that is about to come down.
    """
    waited_on = _VERDICT_PARKS.get(reason)
    if waited_on is None:
        return False
    recorded = _late_run_reading._read_late_run(context.state)
    return recorded.verdict != waited_on or not recorded.answers(context.generation)


def _filled(context: _LateContext, owed: _StagedPark) -> str | None:
    """Put the recorded explanation back into a notice that named it.

    The other half of naming it rather than copying it. Asked ONCE per road a
    sentence takes, and never of what it returns: the two places a rendered
    notice is needed are the post and the thread reading that looks for it,
    and each asks for itself. What is carried between the steps in between --
    on the tick, and on the pinned comment -- is the obligation as it is
    stored, so no road can expand what a previous step already expanded.

    Scoped by the park it explains, because only one park's sentence is worded
    by this orchestrator with a place left in it. Every other park carries an
    agent's or a human's text verbatim -- a categorized question quotes what
    the agent asked -- so one that happens to contain the marker wrote it
    itself, and rewriting it would put words in somebody's mouth and leave the
    posted sentence unfindable on the thread.

    Inside that scope, replacement does not re-scan what it inserts, so one
    pass leaves an explanation's own marker text exactly where the agent wrote
    it; two passes would expand it as though this owner had put it there, and
    the sentence posted and the sentence looked for would stop being the same
    one.

    A park whose record no longer holds its verdict whole answers None
    (`_outlived_verdict`): a `single`'s sentence would name an explanation
    nothing holds, and a `question`'s would ask what the record no longer
    asks, so there is nothing true to say. The obligation stays owed rather
    than being said or dropped here, and goes with its park when that comes
    down ahead of the adjudication such a record buys.

    What goes in is `_quoted`'s rendering of the whole explanation.

    Nothing else is rewritten. A sentence carrying this orchestrator's own
    pinned-state marker is left as its author wrote it, and what keeps it
    findable afterwards is the reader below.
    """
    if _outlived_verdict(context, owed.reason):
        return None
    if owed.reason != _NAMES_THE_EXPLANATION:
        return owed.message
    if RECORDED_EXPLANATION not in owed.message:
        return owed.message
    return owed.message.replace(
        RECORDED_EXPLANATION,
        _quoted(_late_run_reading._read_late_run(context.state).split_blocker),
    )


def _quoted(explanation: str) -> str:
    """This explanation as a comment can carry it, whole and visible.

    Blocked off where a comment can hold the blocks, because inside one an
    opener is shown rather than obeyed and nothing at all is rewritten. The
    quote built to defeat that -- a long fence line of each character -- is
    answered by blocking it off in pieces rather than by saying less of it.

    Unblocked otherwise, with the HTML-comment openers escaped.

    Cut only where neither fits, which nothing this binary records can reach;
    a cut quote says so where it was cut.
    """
    blocked = _notice_fences._quoted_block(explanation)
    if len(blocked) <= _late_session.MAX_QUOTED_BLOCK:
        return blocked
    shown = explanation.replace(_COMMENT_OPEN, _ESCAPED_COMMENT_OPEN)
    if len(shown) <= _late_session.MAX_QUOTED_BLOCK:
        return shown
    log.error(
        "no rendering of a %d-character split-blocker explanation fits one "
        "comment; cutting the quote so the park's sentence can be said at all",
        len(explanation),
    )
    room = _late_session.MAX_QUOTED_BLOCK - len(_CUT_QUOTE)
    return shown[:room] + _CUT_QUOTE


def _owe_notice(context: _LateContext, staged: _StagedPark) -> None:
    """Record this park's sentence as one that has still to be said.

    Staged into memory only, like every other field this mode writes: what
    makes it durable is the write the park itself rides out on, which is what
    keeps the obligation and the park it explains in one write rather than
    two.

    A notice the pinned comment cannot hold is refused, and so is whatever it
    replaces -- the park that owed the older sentence is gone, so keeping it
    would announce the wrong one. What is lost is the retry, not the park and
    not this tick's own attempt to post.

    Whether it fits is measured on the whole comment the write would produce,
    because that comment is shared and what is already in it counts. What it
    is measured beside is the record WITHOUT any obligation already on it,
    since a notice replaces one rather than joining it. A notice that NAMES
    the recorded explanation is measured at the size it is stored at, which is
    this owner's own wording, so no agent's prose can put it past that.

    The ceiling is the reserve granted on top of what the record actually
    costs, never below `MAX_NOTICE_COMMENT` and never past the size a write
    really fails at.
    """
    record = {
        key: held
        for key, held in context.state.state_data.items()
        if key != PARK_NOTICE
    }
    owed = {_REASON: staged.reason, _MESSAGE: staged.message}
    ceiling = min(
        max(
            _late_session.MAX_NOTICE_COMMENT,
            len(pinned_state_body(record)) + _late_session.MAX_NOTICE_BODY,
        ),
        MAX_PINNED_BODY,
    )
    if not _late_result_payloads._fits_the_comment({**record, PARK_NOTICE: owed}, ceiling):
        log.error(
            "issue=#%d the notice for park %s does not fit the pinned "
            "comment; it will be posted once and never retried",
            context.issue.number, staged.reason,
        )
        _notice_settled(context)
        return
    context.state.set(PARK_NOTICE, owed)


def _notice_settled(context: _LateContext) -> None:
    """Drop the obligation, however it ended.

    One name for both endings, because the field records an obligation rather
    than an event: a sentence posted to the thread and a park retired or
    answered before anybody had to read it leave exactly nothing owed.
    """
    context.state.state_data.pop(PARK_NOTICE, None)


def _delivered_id(context: _LateContext, owed: _StagedPark) -> int | None:
    """The id of this notice's own comment on the thread, if it is there.

    The receipt a park notice has, since the post and the write that records
    it are two operations.

    The rendered sentence is looked for inside each comment's body rather
    than a marker, because a park notice carries none of its own: the
    sentence IS the identity. Whatever the shared park put around it, the
    mention included, is outside what is matched, so the same reconciliation
    answers for a notice however it was decorated.

    Taken from the OBLIGATION as it is stored, and rendered here: what is on
    the thread is a sentence with whatever it names put back, and this is the
    one place on this road that puts it back. A caller that rendered it first
    would have this expand it a second time, and an explanation naming the
    marker itself would then stop matching the comment it was posted as.

    The thread is read with the pinned comment named by its IDENTITY rather
    than found by the marker in its body.

    And the receipt has to be OURS, so the author goes through
    the same owner every other receipt this repository reads off a thread does
    (`github.comments.authored_by_us`), and a client with no authenticated
    login of its own to compare against falls back to the text alone exactly
    as those do.

    The highest match is the one reported, so what the watermark is repaired to
    is the last thing said rather than the first.

    A read that could not be taken answers None, which is the safe direction:
    the notice stays owed and is said again, which costs one repeated comment
    and never a silence. So does a sentence naming an explanation the record
    no longer holds, which renders as nothing (`_filled`) and is not looked
    for at all.
    """
    delivered = _filled(context, owed)
    if delivered is None:
        return None
    try:
        thread = context.gh.comments_after(
            context.issue,
            context.state.get(_LAST_ACTION_COMMENT_ID),
            state_comment_id=context.state.comment_id,
        )
    except Exception:
        log.exception(
            "issue=#%d could not be read for a park notice already posted; "
            "leaving it owed rather than assuming it was said",
            context.issue.number,
        )
        return None
    bot_login = context.gh.bot_login
    said = [
        issue_comment.id
        for issue_comment in thread
        if delivered in (issue_comment.body or "")
        and authored_by_us(issue_comment, bot_login=bot_login)
    ]
    return max(said) if said else None
