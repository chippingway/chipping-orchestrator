# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Say once what a standing park is for, and recognize the sentence after a crash.

The protocol the run-limit park and the retry-cap park both keep, written once
over the `park_notice_values.ParkSpec` each declares. Taking the park is the
park's own: it records the sentence the thread is owed beside the flag, in the
caller's write, before a word of it is said. What is here is the rest --
whether the park stands (`stands`), whether the thread already carries the
sentence (`reconcile`), saying it (`deliver`), and saying it from the hold
when nothing ever did (`replay`).

The thread is the record of what was said. A bot-authored comment carrying
the sentence settles the obligation without repeating it, an unreadable thread
keeps it owed and says nothing, and a repair moves the watermark by the rule
the park and the scope it runs in name, which can stop below the notice it
found. None of it grants or spends a launch."""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_receipts as _receipts,
    guards as _guards,
    park_notice_values as _park_notice_values,
    park_watermarks as _park_watermarks,
)

log = logging.getLogger("orchestrator.workflow")


def stands(state: PinnedState, spec: _park_notice_values.ParkSpec) -> bool:
    """Whether this issue is stopped, right now, on the park `spec` names.

    Both halves are asked. The flag alone is every stage's park, and the
    reason alone outlives a park something has already taken down.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return state.get(_pinned_keys.PARK_REASON) == spec.reason


def reconcile(
    gh: GitHubClient, issue: Issue, state: PinnedState, spec: _park_notice_values.ParkSpec,
) -> _park_notice_values.NoticeReading:
    """Discharge an obligation the thread shows was already discharged.

    Asked before anything acts on the obligation, because a pinned write that
    failed after a post that landed claims the opposite of what the issue
    holds -- and the issue is the one of the two that cannot be wrong about
    what was said. What that write was carrying is put back: the sentence is
    marked said, and the watermark is moved by the rule the park and the
    scope this call runs in name (`_repair_watermark`), which is not always
    the one the lost delivery ran under.

    Nothing is posted and nothing is decided. A notice the thread does not
    carry is left exactly as it was, for the delivery to say -- and a thread
    that could not be read is reported as exactly that, since a caller told
    "not there" would say a sentence the issue may already carry.

    An obligation nobody holds reads as `SAID`: there is nothing owed, and
    nothing for the delivery to do about it either.
    """
    message = spec.message(state)
    if message is None:
        return _park_notice_values.NoticeReading.SAID
    delivered = _delivered_id(gh, issue, state, spec, message)
    if delivered is _park_notice_values._UNREADABLE_THREAD:
        return _park_notice_values.NoticeReading.UNREADABLE
    if delivered is None:
        return _park_notice_values.NoticeReading.UNSAID
    log.info(
        "issue=#%d already carries its %s notice; recording it as said rather "
        "than saying it twice",
        issue.number, spec.label,
    )
    spec.settle(state)
    _repair_watermark(gh, issue, state, spec, delivered)
    spec.emit(gh, issue, state, spec.phases.RECONCILED)
    return _park_notice_values.NoticeReading.SAID


def deliver(
    gh: GitHubClient, issue: Issue, state: PinnedState, spec: _park_notice_values.ParkSpec,
) -> bool:
    """Say what a standing park is for, if the thread has not been told.

    Idempotent by what it clears rather than by how often it is called: the
    obligation is dropped by the post that discharges it, so a notice reaches
    the thread once per park.

    The obligation is dropped between the post and the caller's write, which
    is the only order that fails the right way: a crash in that window leaves
    a sentence owed by a thread that already has it, which `reconcile`
    settles, rather than dropping one nobody ever said.

    The mention and the watermark go through the shared park so this notice
    moves the response boundary every other park in this repository moves --
    a comment written before it would otherwise read as an answer to it. A
    bounded park records the thread read through our own identified comments
    and no further. The run-limit park is one: the launch its notice explains
    is very often a resume handed a frozen reply batch -- the guidance a human
    wrote on a parked issue -- and the circuit refused it before any agent read
    a word. Those replies sit below the notice, so the notice-id stamp would
    mark them answered by a run that never happened, and after the grant the
    road that would have delivered them would find nothing to deliver. The
    park keeps the spec's reason, which is what a later tick knows it by.
    """
    message = spec.message(state)
    if message is None:
        return False
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} {message}",
        reason=spec.reason,
        keep_reason=True,
        bounded=spec.bounded,
    )
    spec.settle(state)
    spec.emit(gh, issue, state, spec.phases.DELIVERED)
    return True


def replay(
    gh: GitHubClient, issue: Issue, state: PinnedState, spec: _park_notice_values.ParkSpec,
) -> bool:
    """Say what a standing park is for, if nothing ever did.

    The retry the durable half of a park earns, and the reason the obligation
    is written down at all. A park is exactly the state that stops a tick
    reaching anything: the run-limit park is held ahead of every stage
    handler, and the stages the retry budget gates route an awaiting-human
    issue to a resume or to nothing, so no road the issue has left passes the
    spawn that took the park. A sentence a refused post or an unreadable
    thread left owed would stay owed for as long as the issue is parked, and
    the human would be waiting on a comment nobody was ever going to write.

    So it is asked by the hold, or at the top of the tick, ahead of every road
    a park routes past, and it is idempotent by what it clears: the obligation
    is dropped by the post that discharges it, so a notice reaches the thread
    once per park rather than once per tick. A thread that could not be read
    is left for the next tick rather than posted over.

    The write is taken here rather than left to the caller, because the caller
    is a hold or a tick that may be about to return without writing anything
    at all -- which is exactly how the sentence was stranded. It rides the same
    mention and watermark every park in this repository does, so what it
    consumes is what a park taken now would have consumed.
    """
    if not stands(state, spec) or spec.message(state) is None:
        return False
    reading = reconcile(gh, issue, state, spec)
    if reading is _park_notice_values.NoticeReading.UNREADABLE:
        return False
    if reading is _park_notice_values.NoticeReading.UNSAID:
        deliver(gh, issue, state, spec)
    gh.write_pinned_state(issue, state)
    return True


def _repair_watermark(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    spec: _park_notice_values.ParkSpec,
    delivered: int,
) -> None:
    """Move the watermark toward a notice found on the thread whose write was lost.

    A bounded park, and any park whose repair runs inside a bounded-park scope
    (`park_watermarks.bounded_parks`), walks it: the notice enters the id
    ledger its lost write never reached, and the walk goes through our own
    identified comments and no further, so it stops below the notice wherever
    a reply nobody read sits between the mark and it. Ratcheted straight to
    the notice instead, it would cross the replies a bounded delivery left
    unread beneath it -- for the run-limit park, the ones a refused resume was
    handed, which no agent ever read. Every other repair ratchets the
    watermark to the comment that actually carried the notice.

    The scope asked is the one this repair runs in, not the one the lost
    delivery ran under, and the two can differ: an initial decomposition's
    retry-cap notice delivered outside a bounded scope is repaired by a
    stage-entry replay inside one, so the repair walks where the delivery had
    ratcheted, and can leave the watermark below where the lost write would
    have put it.
    """
    if spec.bounded or _park_watermarks._parks_bounded():
        said_before = _comments._orchestrator_ids(state)
        _comments._track_orchestrator_comment(state, delivered)
        _park_watermarks._stamp_read_this_far(gh, issue, state, said_before)
        return
    prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    if not isinstance(prior, int) or delivered > prior:
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, delivered)


def _delivered_id(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    spec: _park_notice_values.ParkSpec,
    message: str,
) -> int | None | object:
    """The id of this notice's own comment on the thread, if it is there.

    The whole sentence is matched rather than a marker, because this notice
    carries none of its own and the mention prefixed to it is not part of what
    was recorded. The highest match is reported, so the repair works from the
    last thing said rather than the first.

    And the receipt has to be OURS. The sentence is plain text on a public
    thread, so anybody can write it -- and read from anybody, it would
    discharge an obligation nobody discharged: the park would stand with its
    notice marked said, the watermark would be dragged past whatever else was
    written under it, and the human the park was taken for would never be
    told. So the comment is found through the delivery-receipt owner
    (`delivery_receipts.carrying`), which checks the author through
    `github.comments.authored_by_us`, and a client with no authenticated login
    of its own to compare against falls back to the text alone exactly as
    every other receipt read off a thread does.

    A read that could not be taken answers `_UNREADABLE_THREAD`, which is a
    different thing from finding nothing: the notice stays owed either way,
    but only one of the two licenses a comment. Read as a miss, a request that
    failed inside the very window where the sentence is already on the thread
    would post it a second time.
    """
    # The response boundary is the floor an undelivered notice is looked for
    # above. An unbounded delivery whose post came back with an id ratchets it
    # to the notice, so a sentence whose write failed sits ABOVE the mark its
    # post should have moved. Even a completed delivery can leave its notice
    # above the mark: an unbounded post that returned no id leaves the mark
    # where it was, and a bounded delivery walks it only through our own
    # identified comments, so it stops below a reply nobody read.
    try:
        thread = gh.comments_after(issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID))
    except Exception:
        log.exception(
            "issue=#%d could not be read for %s %s notice already posted; "
            "leaving it owed and saying nothing this tick rather than "
            "repeating a sentence the thread may already carry",
            issue.number, _article(spec.label), spec.label,
        )
        return _park_notice_values._UNREADABLE_THREAD
    said = [issue_comment.id for issue_comment in _receipts.carrying(gh, thread, message)]
    return max(said) if said else None


def _article(label: str) -> str:
    """The indefinite article a log line puts before `label`: "an agent-run-limit", "a retry-cap"."""
    return "an" if label[:1] in set("aeiou") else "a"
