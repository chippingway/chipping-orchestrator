# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a `decomposing` tick owes a correction an earlier tick left, and the run it then makes.

Two questions, asked at two points of the tick: a park the attempt is owed, ahead
of the frozen read and the drift check (`recovers_park`), and the attempt itself,
before any decomposer is charged behind it (`run_for_the_tick`).

Why each is asked there, what each standing of the attempt is answered with, and
what holds the tick, is in
`docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`.
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import park_watermarks as _park_watermarks, run_ledger_values as _run_ledger_values
from orchestrator.workflow.stages.decomposition import (
    correction_live as _live,
    correction_notices as _notices,
    correction_road as _road,
    correction_settlement as _settlement,
    correction_source as _source,
    correction_standing as _standing,
    replies as _replies,
    session as _session,
)
from orchestrator.workflow.stages.decomposition.models import _DecomposerRunPlan

log = logging.getLogger("orchestrator.workflow")

_STANDING = _standing.Standing

# What owes a tick's run nothing: no attempt, a resolved one, or one naming another record or cycle.
_PASSIVE = frozenset((_STANDING.ABSENT, _STANDING.RETIRED, _STANDING.DISPLACED, _STANDING.EXHAUSTED))

# What the tick settles before its ordinary run: a passive attempt, any notice
# still held for it dropped, and a stale one, retired.
_SETTLING = _PASSIVE | {_STANDING.STALE}

# A pending attempt this tick gives up rather than launches, save an eligible one
# whose saved command and session a resume may take.
_UNLAUNCHABLE = frozenset((_STANDING.STARTED, _STANDING.CROWDED, _STANDING.UNPROVED, _STANDING.ELIGIBLE))

# What a park's live reading answers that holds the tick with the attempt unspent.
_HOLDING = frozenset((_live.Live.HELD, _live.Live.UNREAD))

# The parent's markers of a split transaction begun: the count written before
# its first child, and the children recorded as each lands
# (`recovery._recover_stale_manifest`).
_SPLIT_BEGUN_MARKERS = (_pinned_keys.EXPECTED_CHILDREN_COUNT, "children")

# Why an attempt was never answered, by what its reading says of it -- an
# exhausted one by whether a correction of it returned.
_UNANSWERED = MappingProxyType({
    _STANDING.STARTED: "was started, but nothing could act on its answer",
    _STANDING.CROWDED: "could not be launched: the pinned comment has no room to record it",
    _STANDING.UNPROVED: "could not be launched: the conversation it would resume could not be read",
    _STANDING.ELIGIBLE: "could not be launched: its saved decomposer command or session cannot be resumed",
    True: "returned, but nothing was made of its answer",
    False: "was given up before it was launched",
})


def recovers_park(gh: GitHubClient, issue: Issue, state: PinnedState) -> Issue | None:
    """Take the park an attempt is owed where none stands; the issue to go on with, None ending the tick.

    A damaged claim ends the tick, and so does whatever
    `correction_settlement.settles_park` holds it over. Where taking an owed park
    met the requirements or the saved context moved, and that settlement lets the
    tick go on, the issue is fetched afresh (`correction_live.controls`), a fetch
    that does not stand ending the tick; otherwise it is the caller's.
    """
    reading = _standing.read(state, issue.number)
    if reading.standing is _STANDING.DAMAGED:
        log.warning(
            "issue=#%d its manifest correction record cannot be read; holding the tick with nothing written "
            "until it is repaired", issue.number,
        )
        return None
    unanswered = _owed_park(state, reading)
    if unanswered is None or _replies.parked(state):
        return issue
    notice = _notice(state, reading, unanswered)
    parked = _notices.parks_once(gh, issue, state, reading.attempt, notice)
    if not _settlement.settles_park(gh, issue, state, reading, parked):
        return None
    if parked is _live.Live.STANDS:
        return issue
    return _live.controls(gh, issue)[1]


def run_for_the_tick(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    replies: _replies.DecomposerReplies | None,
) -> _DecomposerRunPlan:
    """The decomposer run this tick makes once drift, recovery, and the kill switch have had their say.

    The correction an earlier tick left pending first (`reconciles`); then a
    park still standing is resumed on the replies the tick froze -- a drift
    reset took the park down, and with it the session the replies would have
    answered -- and anything else spawns the fresh decomposition, handed that
    same read where the tick froze one.
    """
    reconciled = reconciles(gh, spec, issue, state, replies)
    if reconciled is not None:
        return reconciled
    if replies is not None and _replies.parked(state):
        return _session._resume_decomposer_on_human_reply(gh, spec, issue, state, replies)
    return _session._spawn_fresh_decomposer(gh, spec, issue, state, replies)


def reconciles(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    replies: _replies.DecomposerReplies | None,
) -> _DecomposerRunPlan | None:
    """The plan this tick's correction owes, or None where the tick goes on to its ordinary decomposer road.

    A tick held is a plan with no run (`_held`).
    """
    reading = _standing.read(state, issue.number)
    attempt = reading.attempt
    if reading.standing is _STANDING.DAMAGED:
        return _held(state)
    if reading.standing in _SETTLING:
        settle = _settlement.retires if reading.standing is _STANDING.STALE else _settlement.discards
        return None if settle(gh, issue, state, attempt) else _held(state)
    if _owed_park(state, reading) is None and not _replies.parked(state):
        bounding = replies if replies is not None and replies.bounds(issue, state) else None
        with _park_watermarks.bounded_parks(bounding is not None):
            launched = _road.launch(gh, spec, issue, state, attempt)
        return _DecomposerRunPlan(agent_result=launched, replies=bounding, correction=attempt)
    return _given_up(gh, issue, state, reading)


def _owed_park(state: PinnedState, reading: _standing.CorrectionReading) -> object:
    """Why the attempt `reading` carries is owed a park where none stands, or None where it owes none.

    An eligible one a resume may take (`correction_source.launchable`) owes
    none, being still to launch. An exhausted one owes one only where nothing
    has been charged since it resolved, its context stands, and no split
    transaction stands on the parent, whose markers say its answer was acted on.
    """
    attempt = reading.attempt
    if reading.standing is _STANDING.EXHAUSTED:
        charged_since = _run_ledger_values._runs_used_strictly(state) != attempt.floor
        split = any(state.get(marker) for marker in _SPLIT_BEGUN_MARKERS)
        if charged_since or split or _standing.moved(state, attempt.source) is not None:
            return None
        return attempt.correction is not None
    if reading.standing not in _UNLAUNCHABLE:
        return None
    launchable = _source.launchable(attempt.source.command, attempt.source.session)
    return None if reading.grants and launchable else reading.standing


def _given_up(
    gh: GitHubClient, issue: Issue, state: PinnedState, reading: _standing.CorrectionReading,
) -> _DecomposerRunPlan | None:
    """Exhaust an attempt no launch may be made for, parking for a human first where no park stands.

    None lets a parked tick go on to the reply it waits on, and only once the
    attempt reads spent: an exhaustion that does not land holds the tick, so
    no resume is charged beside an attempt still pending.
    """
    parked = _replies.parked(state)
    attempt = reading.attempt
    notice = _notice(state, reading, reading.standing)
    if not parked and _notices.parks_once(gh, issue, state, attempt, notice) in _HOLDING:
        return _held(state)
    spent = _settlement.spends(gh, issue, state, attempt)
    return None if parked and spent and not state.withheld else _held(state)


def _notice(state: PinnedState, reading: _standing.CorrectionReading, unanswered: object) -> str:
    """What a park over `reading`'s attempt tells the human, `unanswered` naming why its correction answered nothing.

    The notice a park was about to post when its tick ended, where the record
    holds one (`correction_notices.owed`), is said in its own words instead.
    """
    held = _notices.owed(state, reading.attempt)
    if held is not None:
        return held
    diagnostic = reading.attempt.source.diagnostic
    why = _UNANSWERED[unanswered]
    return (
        f"{config.HITL_MENTIONS} decomposer manifest invalid ({diagnostic}); its one automatic correction {why}. "
        "Manual adjudication needed: reply to resume the decomposer session, or edit the issue to decompose it "
        "afresh."
    )


def _held(state: PinnedState) -> _DecomposerRunPlan:
    """A tick that ends here, launching nothing, keeping a checkout a standing park may be keeping for inspection."""
    return _DecomposerRunPlan(agent_result=None, keep_worktree=_replies.parked(state))
