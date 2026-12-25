# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How far a park that ends an agent run may say this thread has been read.

A post can land above a human reply that arrived during the agent run. The
walk stops at the first comment the orchestrator id ledger does not claim, and
advances only through comments this tick actually posted and identified. It
never reads the thread's tip: a tip is where a comment nothing here has looked
at lands, and crossing one is the only failure on this road that a later poll
cannot undo.

It sits in the engine rather than in one stage because every park that waits
for a human after an agent run owes it, and the funnel those parks go through
is `guards.py` beside it: `bounded=True` stamps this walk instead of the id of
the notice the park just posted. The implementing question and checkout parks,
which post and emit for themselves, stamp it directly, and so do the run-limit
notice and the validating stage's parks of a returned verdict
(`stages/validating/review_parks.py`), which post their own notice ahead of
the reads that decide whether a park lands behind it and report the wait only
once their write is down.

The refusal a bare `/orchestrator continue` earns on a park waiting for real
guidance is posted here (`_refuse_parked_continue`), because this walk is what
it ends on. The command reader that classifies it (`messages.py`) is read by
the delivery record this walk moves (`thread_delivery.py`), so a refusal kept
beside that reader would import this owner back through the record.

A disposition whose parks all follow one run can ask for the walk once, for
every park taken inside it (`bounded_parks`), rather than threading the flag
through every owner between the run and a park deep in its disposition: the
initial decomposition's, whose run was handed a frozen reading of a parked
thread, and whose split can park on a lineage it cannot prove, a child it could
not create or seed, or a release refused -- and its retry-cap park, whose lost
write's repair (`park_notices.reconcile`) walks too inside the scope. The
question stage's disposition asks the same way, since each of its five parks
ends the run before it.
The scope is per execution context,
like the edit question (`github/edit_questions.py`), so the threads a tick fans
out across never see each other's.

`guards.py` reads this owner rather than the other way round, so nothing here
may reach back for it: the park is built on the watermark, not beside it.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_fields as _delivery_fields,
    thread_delivery as _thread_delivery,
)

log = logging.getLogger("orchestrator.workflow")

# Whether a park taken in this execution context follows a run that asked for
# the bounded walk on every park its disposition takes.
_BOUNDED: ContextVar[bool] = ContextVar("bounded_parks", default=False)

_CONTINUE_NEEDS_GUIDANCE_MSG = (
    f"{config.HITL_MENTIONS} `/orchestrator continue` needs your actual "
    "guidance here: this park is waiting on a real answer (an agent question, "
    "or a worktree it could not finish), not a generic continue. Reply with "
    "the specific change to make, or relabel the issue, to proceed."
)


@contextmanager
def bounded_parks(applies: bool) -> Iterator[None]:
    """Have every park taken inside the block bounded, as `bounded=True` asks of one, where `applies`."""
    token = _BOUNDED.set(applies)
    try:
        yield
    finally:
        _BOUNDED.reset(token)


def _parks_bounded() -> bool:
    """Whether a park taken here is inside a scope that bounds it (`bounded_parks`)."""
    return _BOUNDED.get()


def _read_this_far(
    gh: GitHubClient, issue: Issue, state: PinnedState, said_before: set,
) -> int | None:
    """How far a park ending a RUN may record this thread as read, or None.

    Past every comment of ours above the watermark and past nothing else. A
    park's notice has to carry the watermark over itself, or the next tick
    reads our own sentence as somebody's fresh guidance and pays a developer
    to answer it. But the run this park ends took minutes, and a human writing
    in that window wrote something no reading here has looked at: carried to
    the thread's tip instead, the notice takes their comment with it and it is
    skipped for good.

    So the walk stops at the first comment that is not ours, which is the
    boundary between what this tick read and what landed behind its back.
    Which comments are ours is read off the ledger every post writes to, since
    that is the one record here that names them. The pinned state comment is
    left out of the read by its id and nothing else: read by its marker
    instead, a reply that merely quotes the marker is invisible to the walk,
    which then steps over it to the notice above and records it read.

    None -- the mark stays where it is -- answers three threads, and none of
    them may fall back to the tip:

    - A post this ledger did not gain. What may be advanced through is a
      comment actually posted and identified, and an id nothing read
      identifies none. Our own unrecorded sentence carries our marker with no
      ledger entry behind it, so every delivery reading refuses it as forged
      and the worst it costs is a poll rather than somebody's comment.
    - A thread with no watermark to walk from. The tip is where the comment
      written DURING the run is too, and nothing distinguishes the two by id;
      the pickup that starts an issue anchors the mark to its own comment so
      that this is a legacy issue rather than the ordinary road.
    - A thread this call cannot re-read, which must not raise. Every caller
      asks this AFTER its notice is on the thread and BEFORE its own write
      records the park, so an exception here strands one notice said with
      nothing durable behind it, and the next poll reruns the agent the notice
      was about and says it again.
    """
    ours = _comments._orchestrator_ids(state)
    if ours == said_before:
        return None
    read_to = state.get(_delivery_fields.PINNED_LAST_ACTION_COMMENT_ID)
    if not isinstance(read_to, int):
        return None
    try:
        thread = gh.comments_after(
            issue, read_to, state_comment_id=state.comment_id,
        )
    except Exception:
        log.exception(
            "issue=#%d could not be re-read for how far its park may record "
            "the thread as read; leaving the watermark where it was so the "
            "park itself is still recorded",
            issue.number,
        )
        return None
    for seen in sorted(thread, key=_comment_id):
        if _comment_id(seen) not in ours:
            break
        read_to = _comment_id(seen)
    return read_to


def _stamp_read_this_far(
    gh: GitHubClient, issue: Issue, state: PinnedState, said_before: set,
) -> None:
    """Record the bounded reading on the state, where there is one to record.

    The conditional IS the rule: an answer of None is a thread this tick may
    not claim to have read any further than it already had, so the mark is
    left exactly where it was. A walk over posts of ours crosses nothing
    unread, so the delivered stretch moves with it where it reached the mark
    (`thread_delivery.reads_through`).
    """
    read_to = _read_this_far(gh, issue, state, said_before)
    if read_to is not None:
        _thread_delivery.reads_through(state, read_to)


def _refuse_parked_continue(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    refused: Iterable = (),
) -> None:
    """Consume a content-free `/orchestrator continue` and post a refusal on a
    park that needs real human guidance, leaving the issue parked.

    Shared by the dev-parking stages (`implementing`, `documenting`,
    `validating`, `resolving_conflict`): a bare continue on a non-retryable
    park carries no answer, so post a single note and advance the issue
    watermark past BOTH the command and the refusal (so neither re-fires next
    tick and the refusal is not re-posted every poll). `awaiting_human` stays
    set. Mutates in-memory state only; the caller writes pinned state.

    `refused` is the batch the caller CLASSIFIED, and the watermark is taken
    from it rather than from the thread's tip: guidance can land between the
    caller's read and this post, and the tip would mark it answered by a
    refusal that never considered it. Past the refusal itself the bounded walk
    (`_stamp_read_this_far`) carries the mark through our own identified
    comments and no further. A caller whose own settlement consumes the batch
    passes nothing and the walk is the whole of what happens.
    """
    said_before = _comments._orchestrator_ids(state)
    prior = state.get(_delivery_fields.PINNED_LAST_ACTION_COMMENT_ID)
    read_to = max(
        (
            comment.id for comment in refused
            if isinstance(getattr(comment, "id", None), int)
        ),
        default=0,
    )
    if isinstance(prior, int):
        read_to = max(read_to, prior)
    if read_to:
        state.set(_delivery_fields.PINNED_LAST_ACTION_COMMENT_ID, read_to)
    _comments._post_issue_comment(gh, issue, state, _CONTINUE_NEEDS_GUIDANCE_MSG)
    _stamp_read_this_far(gh, issue, state, said_before)


def _comment_id(seen) -> int:
    """One comment's own address, or 0 for one nothing here can name."""
    identified = getattr(seen, "id", None)
    return identified if isinstance(identified, int) else 0
