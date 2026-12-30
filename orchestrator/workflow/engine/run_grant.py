# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one command that moves an issue off its spent agent-run ledger.

`/orchestrator add-agent-runs N` is read here only while the park stands and
only from a trusted author, once `run_grant_request.py` has settled what the
words ask for. It sets what an issue may spend and returns no spent run. What a
grant writes, what a refusal leaves, and which comments either consumes are in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import carries_own_marker, filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    park_notices as _park_notices,
    run_budget as _run_budget,
    run_grant_request as _run_grant_request,
    run_ledger as _run_ledger,
    run_ledger_values as _run_ledger_values,
    run_limit_state as _run_limit_state,
    run_limit_values as _run_limit_values,
)

log = logging.getLogger("orchestrator.workflow")

# Stamped on the answer one request earns, whichever answer it is, and scoped
# to the comment that carried it. A second request is a second decision and
# owes its own sentence, while an unscoped marker would read the first answer
# as the answer to every request after it.
_REFUSED_MARKER = (
    "<!--orchestrator-add-agent-runs-refused"
    ":issue={issue}:comment={comment}-->"
)

_GRANTED_MARKER = (
    "<!--orchestrator-add-agent-runs-granted"
    ":issue={issue}:comment={comment}-->"
)

_REFUSAL_NOTICE = (
    "{mentions} that `/orchestrator add-agent-runs` request is not one this "
    "park can act on: it takes a whole number of runs from 1 to {maximum}, "
    "on a line of its own. Nothing moved -- this issue's allowance and the "
    "runs spent against it are exactly where they were, and it is still "
    "parked. Say it again with a count in that range.\n\n{marker}"
)

_GRANT_NOTICE = (
    ":arrows_counterclockwise: granting {added} more agent run(s): this "
    "issue's lifetime allowance is now {allowance}, against {used} already "
    "spent. What was spent stays spent -- this widens the ceiling rather than "
    "returning a run -- so the issue stops here again once it reaches "
    "it.\n\n{marker}"
)


def _lifts_the_park(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> bool:
    """Whether a human has just bought this issue past its spent ledger.

    True means the grant has gone to the pinned writer with the park down, and
    this hold no longer stops the tick.

    False is every other reading: no such park standing, one that still owes
    the thread its sentence, no command on the thread, an untrusted one, a
    request this park cannot act on (which earns its receipt on the way past),
    and a thread that could not be read at all.
    """
    unanswerable = (
        not _park_notices.stands(state, _run_limit_state.RUN_LIMIT_PARK)
        or _run_limit_state._owed_notice(state) is not None
    )
    if unanswerable:
        return False
    try:
        thread = gh.comments_after(
            issue, state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
            state_comment_id=state.comment_id,
        )
    except Exception:
        log.exception(
            "issue=#%d could not be read for the command that buys it more "
            "agent runs; holding the park this tick",
            issue.number,
        )
        return False
    request = _run_grant_request._requested(filter_trusted(thread))
    if request is None:
        return False
    if request.added is None:
        _refuse_request(gh, issue, state, request, thread)
        return False
    _grant_runs(gh, issue, state, request, thread)
    return True


def _grant_runs(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    request: _run_grant_request._Request,
    thread: list,
) -> None:
    """Buy this issue the runs one request asks for, and take its park down.

    The allowance is written as `used + N`, the acknowledgement is said once per
    request (`_said`), and the park the refused launch was on is put back
    (`run_limit_state._restore_displaced`). A notice record nothing can read is
    dropped with the park it belonged to. The budget stream is told last, after
    the write that carries the new ceiling, and without asking whether it landed.
    """
    ledger = _run_ledger._read_ledger(state)
    allowance = ledger.used + request.added
    log.info(
        "issue=#%d was granted %d more agent run(s) by a trusted operator "
        "command; its lifetime allowance is now %d against %d spent",
        issue.number, request.added, allowance, ledger.used,
    )
    marker = _GRANTED_MARKER.format(
        issue=issue.number, comment=request.comment_id,
    )
    _said(gh, issue, state, thread, (marker, _GRANT_NOTICE.format(
        added=request.added,
        allowance=allowance,
        used=ledger.used,
        marker=marker,
    )))
    state.set(_run_ledger_values.AGENT_RUN_ALLOWANCE, allowance)
    _run_limit_state._restore_displaced(state)
    _run_limit_state.RUN_LIMIT_PARK.settle(state)
    _consumed(gh, issue, state, (request, thread), _run_limit_values.RunLimitPhase.GRANTED)
    _run_budget._emit_extension(gh, issue, _run_ledger._read_ledger(state))


def _refuse_request(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    request: _run_grant_request._Request,
    thread: list,
) -> None:
    """Tell the thread what a request has to say, once, and stay parked with both counts as they were."""
    log.info(
        "issue=#%d asked for more agent runs in a request this park cannot "
        "act on; leaving the ledger where it was and saying so",
        issue.number,
    )
    marker = _REFUSED_MARKER.format(
        issue=issue.number, comment=request.comment_id,
    )
    _said(gh, issue, state, thread, (marker, _REFUSAL_NOTICE.format(
        mentions=config.HITL_MENTIONS,
        maximum=_run_grant_request.MAX_RUNS_PER_COMMAND,
        marker=marker,
    )))
    _consumed(gh, issue, state, (request, thread), _run_limit_values.RunLimitPhase.REFUSED)


def _said(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    thread: list,
    said: tuple[str, str],
) -> None:
    """Write one answer to the thread, unless the thread already carries it.

    `said` is the marker that identifies this receipt and the body carrying
    it. Which comment counts as one is `github.comments.carries_own_marker`'s to say.
    """
    marker, body = said
    if carries_own_marker(
        thread, marker, bot_login=gh.bot_login,
    ):
        return
    _comments._post_issue_comment(gh, issue, state, body)


def _consumed(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    answered: tuple,
    phase: _run_limit_values.RunLimitPhase,
) -> None:
    """Consume what this tick may claim to have answered, and record the tick.

    `answered` is the request and the read it came out of, and
    `_answered_through` says how far the mark may move. It is ratcheted rather
    than set, so a mark already past what this tick saw is left where it is.

    The write is taken here rather than left to the caller, which has none for
    it: a refusal returns to a hold that dispatches nothing, and a grant goes on
    toward a stage handler, which reads this issue's state back from the pinned
    comment. A grant that is not durable by then is a park that read puts
    straight back.
    """
    consumed = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    through = _answered_through(gh, issue, state, *answered)
    if through is not None and (not isinstance(consumed, int) or through > consumed):
        state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, through)
    _run_limit_state.RUN_LIMIT_PARK.emit(gh, issue, state, phase)
    gh.write_pinned_state(issue, state)


def _answered_through(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    request: _run_grant_request._Request,
    thread: list,
) -> int | None:
    """The last comment this tick may claim to have answered, or None with no mark to stay at.

    The batch the request was read out of, extended over our own comments written
    under it, so the road a grant opens finds no answer of ours where it looks
    for a human's words, and stopped by the first that is not ours: a mark that
    stops one comment short costs a tick rather than somebody's unread word. A
    read in which somebody else's comment comes before one of ours -- a reply
    before the park's notice, a command before the receipt of an answer whose
    write was lost -- is walked from the mark instead, which leaves the command
    unread with its receipt on the thread. Both reads leave out the pinned
    comment by its id alone, since a reply quoting the state marker is
    somebody's unread comment too.

    A thread that cannot be re-read answers with the batch alone -- or with
    the mark, where the walk would have started there. The receipt is then read
    back as a fresh comment by a later tick, which is what its marker and the
    id ledger are there to settle -- and far cheaper than a mark past comments
    nobody has read.
    """
    ours = (_comments._orchestrator_ids(state), gh.bot_login)
    said = [read.id for read in thread if _ours(read, ours)]
    answered = request.consumed
    if said and any(
        read.id < max(said) and not _ours(read, ours) for read in thread
    ):
        answered = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
        if not isinstance(answered, int):
            return None
    try:
        written = gh.comments_after(
            issue, answered, state_comment_id=state.comment_id,
        )
    except Exception:
        log.exception(
            "issue=#%d could not be re-read for the answer just written to "
            "it; consuming no further than the batch the command was read "
            "out of and leaving that answer for the next tick",
            issue.number,
        )
        return answered
    for posted in written:
        if not _ours(posted, ours):
            break
        answered = posted.id
    return answered


def _ours(posted, ours: tuple) -> bool:
    """Whether one comment is this orchestrator's, by ledger or by marker.

    The marker answers where a write that never landed left the id nowhere.
    `ours` is the id ledger and the login this client posts under, read once
    by the caller for every comment it asks about.
    """
    recorded, bot_login = ours
    return posted.id in recorded or carries_own_marker(
        (posted,), _comments._ORCH_COMMENT_MARKER, bot_login=bot_login,
    )
