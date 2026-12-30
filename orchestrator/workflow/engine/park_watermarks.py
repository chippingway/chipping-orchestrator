# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How far a park that ends an agent run may say this thread has been read.

A post can land above a human reply that arrived during the agent run. The
walk stops at the first comment the orchestrator id ledger does not claim. It
never reads the thread's tip: a tip is where a comment nothing here has looked
at lands, and crossing one is the only failure on this road that a later poll
cannot undo. Which parks take the walk, and how each asks for it, are in
`docs/state-machine.md#pinned-state` ("Pinned state", the HITL park), and for
the question stage in `docs/state-machine.md#_handle_question-label-question`.

The refusal a bare `/orchestrator continue` earns on a park waiting for real
guidance is posted here (`_refuse_parked_continue`), because this walk is what
it ends on. The command reader that classifies it (`messages.py`) is read by
the delivery record this walk moves (`thread_delivery.py`), so a refusal kept
beside that reader would import this owner back through the record.

A disposition whose parks all follow one run can ask for the walk once, for
every park taken inside it (`bounded_parks`), rather than threading the flag
through every owner between the run and a park deep in its disposition.
The scope is per execution context, like the edit question
(`github/edit_questions.py`), so the threads a tick fans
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
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    thread_delivery as _thread_delivery,
)

log = logging.getLogger("orchestrator.workflow")

# Whether a park taken in this execution context is bounded without asking for
# it (`bounded_parks`).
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

    Through the unbroken run of our own comments above the watermark, as the
    ledger names them: the first comment that is not ours is the
    boundary between what this tick read and what landed behind its back.
    The pinned state comment is left out of the read by its id and nothing
    else: read by its marker instead, a reply that merely quotes the marker is
    invisible to the walk, which then steps over it to the notice above and
    records it read.

    None -- the mark stays where it is -- answers a notice whose id the ledger
    did not gain, a thread with no watermark to walk from, and one this call
    cannot re-read, which is logged and never raised
    (`docs/state-machine.md#pinned-state`, "Pinned state", the HITL park).
    """
    ours = _comments._orchestrator_ids(state)
    if ours == said_before:
        return None
    read_to = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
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
    """Record the bounded reading on the state, or leave the mark where it was where there is none.

    A walk over posts of ours crosses nothing unread, so the delivered stretch
    moves with it where it reached the mark (`thread_delivery.reads_through`).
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

    Mutates in-memory state only; the caller writes pinned state.

    `refused` is the batch the caller CLASSIFIED, and the watermark is taken
    from it rather than from the thread's tip: guidance can land between the
    caller's read and this post, and the tip would mark it answered by a
    refusal that never considered it. Past the refusal itself the bounded walk
    (`_stamp_read_this_far`) carries the mark through our own identified
    comments and no further. A caller whose own settlement consumes the batch
    passes nothing and the walk is the whole of what happens.
    """
    said_before = _comments._orchestrator_ids(state)
    prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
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
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, read_to)
    _comments._post_issue_comment(gh, issue, state, _CONTINUE_NEEDS_GUIDANCE_MSG)
    _stamp_read_this_far(gh, issue, state, said_before)


def _comment_id(seen) -> int:
    """One comment's own address, or 0 for one nothing here can name."""
    identified = getattr(seen, "id", None)
    return identified if isinstance(identified, int) else 0
