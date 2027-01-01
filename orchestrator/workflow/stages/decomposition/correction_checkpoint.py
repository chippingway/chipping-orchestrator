# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Arm, read back, exhaust, and retire one manifest correction, each write one guarded commit.

What an arming, an exhaustion, and a retirement are each decided on, and why a
resolution over a run count that does not cover every charge is refused, is in
`docs/state-machine.md#pinned-state` ("Pinned state"). None of them charges,
starts, or invokes anything.
"""
from __future__ import annotations

from functools import partial

from github.Issue import Issue

from orchestrator.agents.models import AgentInvocation
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import run_ledger_values as _run_ledger_values
from orchestrator.workflow.stages.decomposition import (
    correction_commits as _commits,
    correction_records as _records,
    correction_room as _room,
    correction_standing as _standing,
)

_REFUSAL = _commits.CorrectionRefusal
_STAGE = _records.CorrectionStage

# What an arming and a retirement are decided on beside the attempt and the
# cycle: the context the source was armed under, and the run ledger it was the
# last charge of.
_EVIDENCED = (*_standing.CONTEXT, *_standing.LEDGER)


def arm(
    gh: GitHubClient, issue: Issue, state: PinnedState, source: _records.CorrectionSource,
) -> _commits.CorrectionOutcome:
    """Land the one correction allowance `source`'s rejected answer earns, over the comment `state` names.

    STANDING is an earlier arming of the same source read back, with nothing
    sent. On that or on LANDED the attempt is laid onto `state` as the comment's,
    and what that comment says of it -- ELIGIBLE where its launch may be made
    now -- rides the answer.
    """
    commit = _commits.CorrectionCommit(gh, issue, state, source.invocation)
    fresh = commit.fresh()
    if isinstance(fresh, _commits.CorrectionOutcome):
        return fresh
    attempt = _records.CorrectionAttempt(source)
    if _records.read(fresh) == attempt:
        return commit.standing(fresh)
    refused = _arming_refusal(fresh, attempt, issue.number)
    if refused is not None:
        return commit.refused(refused, fresh)
    return commit.lands(fresh, attempt, _EVIDENCED, partial(_has_room, attempt))


def read_back(gh: GitHubClient, issue: Issue, state: PinnedState) -> _commits.CorrectionOutcome:
    """What `issue`'s record says of its correction attempt, read afresh and laid onto `state`; nothing is sent.

    STANDING with the reading's standing (`correction_standing.read`), ABSENT
    included. A comment that will not read, is not admitted, or is not the one
    `state` names is refused: none of them says whether a write landed.
    """
    commit = _commits.CorrectionCommit(gh, issue, state)
    fresh = commit.fresh()
    if isinstance(fresh, _commits.CorrectionOutcome):
        return fresh
    return commit.standing(fresh)


def exhaust(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    attempt: _records.CorrectionAttempt,
    correction: AgentInvocation | None = None,
) -> _commits.CorrectionOutcome:
    """Spend `attempt`, naming `correction` where its launch returned one, over the comment `state` names.

    `correction` has to pass `CorrectionSource.charged_after`. An attempt already
    exhausted is STANDING, whatever correction its record names.
    """
    commit = _commits.CorrectionCommit(gh, issue, state, attempt.source.invocation)
    pending = _pending_attempt(commit, attempt, _STAGE.EXHAUSTED)
    if isinstance(pending, _commits.CorrectionOutcome):
        return pending
    fresh, standing = pending
    if correction is not None and not attempt.source.charged_after(correction):
        return commit.refused(_REFUSAL.UNRELATED, fresh)
    floor = standing.floor_on(fresh)
    if floor is None:
        return commit.refused(_REFUSAL.UNCOUNTED, fresh)
    return commit.lands(fresh, standing.resolved(_STAGE.EXHAUSTED, floor, correction), _standing.LEDGER)


def retire(
    gh: GitHubClient, issue: Issue, state: PinnedState, attempt: _records.CorrectionAttempt,
) -> _commits.CorrectionOutcome:
    """Retire `attempt` over the comment `state` names, where that comment proves its context moved.

    Decided on the evidence as well as the attempt, so a baseline or a pin
    put back since refuses it. One already retired is STANDING.
    """
    commit = _commits.CorrectionCommit(gh, issue, state, attempt.source.invocation)
    pending = _pending_attempt(commit, attempt, _STAGE.RETIRED)
    if isinstance(pending, _commits.CorrectionOutcome):
        return pending
    fresh, standing = pending
    if _standing.moved(fresh, attempt.source) is not _standing.Standing.STALE:
        return commit.refused(_REFUSAL.NO_EVIDENCE, fresh)
    floor = standing.floor_on(fresh)
    if floor is None:
        return commit.refused(_REFUSAL.UNCOUNTED, fresh)
    return commit.lands(fresh, standing.resolved(_STAGE.RETIRED, floor), _EVIDENCED)


def _pending_attempt(
    commit: _commits.CorrectionCommit, attempt: _records.CorrectionAttempt, asked: _records.CorrectionStage,
) -> tuple[PinnedState, _records.CorrectionAttempt] | _commits.CorrectionOutcome:
    """The fresh reading and `attempt` pending on it, or the answer that ends a resolution first.

    No attempt of its source is ABSENT; one already resolved as `asked` is
    STANDING, nothing sent; one resolved the other way is RESOLVED.
    """
    fresh = commit.fresh()
    if isinstance(fresh, _commits.CorrectionOutcome):
        return fresh
    standing = _records.read(fresh)
    if standing is None or standing.source != attempt.source:
        return commit.refused(_REFUSAL.ABSENT, fresh)
    if standing.stage is asked:
        return commit.standing(fresh)
    if standing.stage is not _STAGE.PENDING:
        return commit.refused(_REFUSAL.RESOLVED, fresh)
    return fresh, standing


def _arming_refusal(fresh: PinnedState, attempt: _records.CorrectionAttempt, issue_number: int) -> _REFUSAL | None:
    """Why `attempt` may not be armed over `fresh`, or None.

    Whatever the record carries has to be bound to it and give way -- resolved, and
    covering no charge at or past this source's -- and the source has to be the last
    charge the ledger counts, with no start behind it the ledgers show or cannot
    rule out, its requirements and saved conversation the ones the record names.
    """
    standing = _records.read(fresh)
    owed_at = attempt.owed_at
    refusals = (
        (standing is not None and not standing.source.binds(fresh, issue_number), _REFUSAL.DISPLACED),
        (standing is not None and standing.stage is _STAGE.PENDING, _REFUSAL.UNRESOLVED),
        (standing is not None and standing.covers(owed_at), _REFUSAL.SUPERSEDED),
        (_run_ledger_values._runs_used_strictly(fresh) != owed_at, _REFUSAL.SUPERSEDED),
        (_standing.started(fresh, owed_at), _REFUSAL.SUPERSEDED),
        (_standing.moved(fresh, attempt.source) is not None, _REFUSAL.UNSAVED),
    )
    return next((refusal for refused, refusal in refusals if refused), None)


def _has_room(attempt: _records.CorrectionAttempt, candidate: PinnedState) -> _REFUSAL | None:
    """None where `candidate` has room for `attempt` at its widest resolution; NO_ROOM otherwise."""
    return None if _room.resolves(candidate.state_data, attempt) else _REFUSAL.NO_ROOM
