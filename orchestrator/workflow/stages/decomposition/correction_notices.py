# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The receipt a park over a manifest correction ends on, and the park a later tick owes without saying it twice.

A park over an attempt taken as its run returns holds its notice on the record
before posting it (`owing`), so a post that never landed is said in its own words
rather than in what the attempt alone recalls. The receipt a notice ends on is
how a later tick finds one posted ahead of a park write that did not land
(`parks_once`).

When a park is taken, and how it is bounded, is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging
from functools import partial

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    guards as _guards,
    park_watermarks as _park_watermarks,
    record_admission as _record_admission,
)
from orchestrator.workflow.stages.decomposition import (
    correction_live as _live,
    correction_records as _records,
    correction_room as _room,
    ready_readings as _ready_readings,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")

_RECEIPT = "<!--orchestrator-decomposer-correction:issue={issue}:source={nonce}-->"

_OWED = _state._DECOMPOSER_CORRECTION_NOTICE

# The members of an owed notice: the source it is the park of, and its words.
_SOURCE = "source"
_MESSAGE = "message"


def receipted(message: str, attempt: _records.CorrectionAttempt | None) -> str:
    """`message` ending on `attempt`'s receipt, or as it is where the park is over no attempt."""
    if attempt is None:
        return message
    return f"{message}\n\n{_receipt(attempt)}"


def owing(
    gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt | None, message: str,
) -> str | None:
    """The notice the park over `attempt` posts, held on the record first; None where it may not be posted now.

    `message` is written ahead of the post, only over the comment the tick last
    synced with (`record_admission.strictly_written`) -- whole, or as much of
    its start as the comment has room for (`correction_room.notice_held`) -- and
    dropped from `state` once held, for the write recording the park to land
    without it. The post is `message` whole where one comment can carry it, and the
    words held otherwise -- measured as posted, the comment marker included --
    so a notice longer than GitHub takes is never sent to be refused. It may not be
    posted where the pinned comment and the issue, read afresh behind that write
    (`correction_live.answers`), no longer stand, or where the write left the
    caller's state withheld. A park over no attempt posts `message` as it is.
    """
    if attempt is None:
        return message
    held = {_SOURCE: attempt.source.invocation.nonce, _MESSAGE: message}
    held[_MESSAGE] = _room.notice_held(state.state_data, _OWED, held, _MESSAGE)
    state.set(_OWED, held)
    if not _record_admission.strictly_written(gh, issue, state):
        log.warning("issue=#%d its manifest correction's park could not be held before its notice", issue.number)
    live = _live.answers(gh, issue, state, attempt.source)
    if live is not _live.Live.STANDS or state.withheld:
        log.info("issue=#%d reads %s behind its correction's held notice; parking nothing", issue.number, live.value)
        return None
    state.state_data.pop(_OWED, None)
    posted = receipted(message, attempt)
    rendered = _comments._with_orch_marker(posted)
    return posted if len(rendered) <= MAX_PINNED_BODY else receipted(held[_MESSAGE], attempt)


def recorded(
    gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt | None,
) -> bool:
    """Write the park `state` stages; whether it landed, so the attempt it stands over may be resolved behind it.

    A park over an attempt is a strict write (`record_admission.strictly_written`)
    held to `correction_live.resolves`. One not known to have landed leaves its
    notice on the thread, whose receipt a later tick records the park over. A park
    over no attempt is written whole and answers True, its landing not checked.
    """
    if attempt is None:
        gh.write_pinned_state(issue, state)
        return True
    still = partial(_live.resolves, gh, issue, state, attempt.source)
    if _record_admission.strictly_written(gh, issue, state, still=still):
        return True
    log.warning("issue=#%d its manifest correction's park did not land; resolving nothing behind it", issue.number)
    return False


def owed(state: PinnedState, attempt: _records.CorrectionAttempt) -> str | None:
    """The notice a park over `attempt` was about to post when its tick ended, or None where the record holds none."""
    held = state.get(_OWED)
    nonce = attempt.source.invocation.nonce
    if not isinstance(held, dict) or held.get(_SOURCE) != nonce:
        return None
    message = held.get(_MESSAGE)
    return message if isinstance(message, str) and message else None


def parks_once(
    gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt, message: str,
) -> _live.Live:
    """Park on `message` for `attempt`, or record the park a notice of ours already said; what the issue read as.

    STANDS where the park was written, and UNREAD where that write is not known to
    have landed or the thread would not read. Otherwise it is the answer the pinned
    comment and the issue gave, read afresh behind the thread's read and ahead
    of any post or write (`correction_live.answers`), and nothing is said or
    written.

    A thread with no boundary stands the park on its notice, as the run's own park
    would have. Only a park this call posts is announced on the event stream: one
    recorded over an earlier notice is left to the tick that posted it.
    """
    floor = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    try:
        thread = list(gh.comments_after(issue, floor, state_comment_id=state.comment_id))
    except Exception:
        log.exception("issue=#%d could not be read for its manifest correction's park; holding it", issue.number)
        return _live.Live.UNREAD
    said = _ready_readings.found(gh, state, thread, _receipt(attempt))
    live = _live.answers(gh, issue, state, attempt.source)
    if live is not _live.Live.STANDS:
        log.info("issue=#%d reads %s ahead of its correction's park; parking nothing", issue.number, live.value)
        return live
    bounded = isinstance(floor, int)
    if said is None:
        _guards._park_awaiting_human(
            gh, issue, state, receipted(message, attempt),
            bounded=bounded,
            reason="decomposer_invalid_manifest",
            agent_role="decomposer",
            session_id=attempt.source.session,
            retry_count=_guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
        )
    else:
        _recorded_over(gh, issue, state, said, bounded=bounded)
    state.state_data.pop(_OWED, None)
    return live if recorded(gh, issue, state, attempt) else _live.Live.UNREAD


def _recorded_over(gh: GitHubClient, issue: Issue, state: PinnedState, said: int, *, bounded: bool) -> None:
    """Stage the park the notice `said` already announced, that notice taken into our ledger.

    `bounded` walks the reply boundary through our own comments and no further
    (`park_watermarks._stamp_read_this_far`); False sets it on the notice.
    """
    before = _comments._orchestrator_ids(state)
    _comments._track_orchestrator_comment(state, said)
    state.set(_pinned_keys.AWAITING_HUMAN, True)
    state.set(_pinned_keys.PARK_REASON, None)
    if bounded:
        _park_watermarks._stamp_read_this_far(gh, issue, state, before)
    else:
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, said)


def _receipt(attempt: _records.CorrectionAttempt) -> str:
    """The hidden receipt a park over `attempt` ends on."""
    source = attempt.source.invocation
    return _RECEIPT.format(issue=source.issue, nonce=source.nonce)
