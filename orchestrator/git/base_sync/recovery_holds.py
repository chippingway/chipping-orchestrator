# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hold, and answer, an auto-rebase anchor the ordinary recovery cannot reach.

That road starts from a head it can read, over a checkout the refresh walked.
What a checkout whose base lag cannot be counted, and a tick the refresh never
reached, are owed instead is in `docs/state-machine.md#pinned-state` ("Pinned
state").

The hold reads the refusals it releases for off their own owners -- the
hard-skip off `refresh_selection`, the late claims off `frozen` -- so it and
the walk it waits on cannot come to disagree about either.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from github.Issue import Issue

from orchestrator.git.base_sync import (
    attempt_records as _attempt_records,
    frozen as _frozen,
    refresh_selection as _refresh_selection,
    replay_cleanup as _replay_cleanup,
    replay_publication_parks as _replay_publication_parks,
    snapshot,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoveryContext,
)
from orchestrator.git.base_sync.state import (
    _AUTO_REBASE_PARK_REASONS,
    _PENDING_PUSH_SHA,
    _PR_REFRESH_DETOUR_LABELS,
    log,
)
from orchestrator.git.verification import probes as _probes
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _worktree_naming,
    paths as _worktree_paths,
)
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys

# Why a checkout the base lag could not even be counted over is not one a
# recovery may read, in the terms the abort's own notice is built around.
_UNREADABLE_CHECKOUT = (
    "the checkout's HEAD could not be compared against the base branch -- the "
    "commit it names is missing or unreadable in this worktree -- so nothing "
    "the interrupted rebase left behind could be read back and verified."
)


def _recovery_holds_dispatch(
    issue: Issue,
    label: str | None,
    state: PinnedState,
    worktree: Path,
) -> bool:
    """Whether an unfinished auto-rebase attempt holds this issue's handler.

    Every label the refresh does not drive is held. On one it does, a late claim
    releases the hold, since the dispatcher's own reconciliation answers that ahead
    of every stage handler and asks this again once it has run, and so does a
    checkout nothing can read under a park of the refresh's own (`_refresh_reaches`).

    An operator's hard-skip releases on every label, since no handler runs
    under one. Asked of the label the dispatcher resolved rather than read
    again, so the handler this holds back and the stage this reads are one.
    """
    if not state.get(_PENDING_PUSH_SHA) or _refresh_selection._hard_skipped(
        issue, int(issue.number),
    ):
        return False
    if label not in _PR_REFRESH_DETOUR_LABELS:
        return True
    if _frozen._late_claims(state):
        return False
    if not worktree.is_dir():
        return True
    return _refresh_reaches(worktree, int(issue.number), state)


def _refresh_reaches(
    worktree: Path, issue_number: int, state: PinnedState,
) -> bool:
    """Whether the hold waits on the refresh for a checkout that is on disk.

    Asked last, because it is the only question in the hold that costs git.

    Only a refresh's own park over a HEAD nothing can read ends the wait, since past
    it the reply that retries is the refresh's own.

    The HEAD is proved to be a commit rather than read as a name, because a
    ref pointed at an object this store does not hold still names one -- and
    the refresh cannot count that checkout's lag.
    """
    head = _probes._head_sha(worktree)
    if head and _probes._commit_present(worktree, head):
        return True
    if state.get(_pinned_keys.AWAITING_HUMAN) and (
        state.get(_pinned_keys.PARK_REASON) in _AUTO_REBASE_PARK_REASONS
    ):
        return False
    log.warning(
        "issue=#%d carries an auto-rebase anchor over a checkout at %s whose "
        "HEAD %r is not a commit this store can read, and no refresh has "
        "parked it yet; holding its handler for the refresh to answer",
        issue_number, worktree, head,
    )
    return True


def _answers_an_unreadable_checkout(
    context: _AutoRebaseContext,
    consumed_comment_id: int | None,
    **answers: Callable[..., object] | None,
) -> bool:
    """Ask for the guarded rollback over a checkout whose lag against base could not be counted.

    Left alone, the anchor would stand for as long as the count fails: the refresh
    stops before the recovery, and the dispatcher defers to one that never comes.

    `answers` are the workflow recovery's, handed on to the abort's recovery
    context (`_AutoRebaseRecoveryContext`). An answer not handed in is the
    context's None.
    """
    return snapshot._abort_recovery_unverified(
        _AutoRebaseRecoveryContext(
            gh=context.gh,
            spec=context.spec,
            issue=context.issue,
            state=context.state,
            worktree=context.worktree,
            pr_number=context.pr_number,
            label=context.label,
            pending_pre_rebase_sha=str(context.pending_pre_rebase_sha),
            pending_rewrite=_attempt_records._pending_rewrite(context.state),
            unparking_consumed_max=consumed_comment_id,
            **answers,
        ),
        _UNREADABLE_CHECKOUT,
    )


def _held_anchor_context(gh, spec, issue, state, label) -> _AutoRebaseRecoveryContext:
    """The recovery context an anchor the dispatcher holds a handler back for is read and answered in."""
    return _AutoRebaseRecoveryContext(
        gh=gh,
        spec=spec,
        issue=issue,
        state=state,
        worktree=_worktree_paths._worktree_path(spec, issue.number),
        pr_number=int(state.get(_pinned_keys.PR_NUMBER) or 0),
        label=str(label or ""),
        pending_pre_rebase_sha=str(state.get(_PENDING_PUSH_SHA)),
        pending_rewrite=_attempt_records._pending_rewrite(state),
    )


def _answers_a_held_anchor(
    context: _AutoRebaseRecoveryContext,
    proves_before_a_park: Callable[[_AutoRebaseRecoveryContext], bool] | None = None,
) -> None:
    """What an anchor the dispatcher holds a handler back for is owed.

    Where the refresh drives the label, a restore of a checkout not found on disk
    is attempted (`_restores_the_checkout`), for the next refresh to walk, and
    nothing else. Where it does not, the refresh's own ineligible road is taken
    here, toward a clear or the stranded park, and with none found toward the
    park, since there is no head to read. Nothing is answered where
    `_stands_on_its_branch` refuses.

    `proves_before_a_park` is what the workflow's recovery asks before that park
    keeps the attempt (`_AutoRebaseRecoveryContext.proves_before_a_park`).
    """
    context = replace(context, proves_before_a_park=proves_before_a_park)
    if context.label in _PR_REFRESH_DETOUR_LABELS:
        if not context.worktree.is_dir():
            _restores_the_checkout(context.spec, context.issue.number, context.state)
        return
    if not _stands_on_its_branch(context):
        return
    if context.worktree.is_dir():
        _replay_cleanup._answers_an_ineligible_label(context)
    else:
        _replay_publication_parks._park_stranded_recovery(context)


def _stands_on_its_branch(context: _AutoRebaseRecoveryContext) -> bool:
    """Whether the record and the checkout let the ineligible road answer a held anchor.

    The record has to name a branch live work may use (`naming._admitted_branch`), and
    a tree at its path be proven the issue's own, one an unfinished rebase of it left
    detached included (`creation._retained_checkout`). A refusal has been said where
    it was met, and the hold stands with every record kept and nothing posted.
    """
    if _worktree_naming._admitted_branch(context.state, context.spec, context.issue.number) is None:
        log.warning(
            "issue=#%d records no branch live work may use; holding its auto-rebase "
            "anchor with nothing answered", context.issue.number,
        )
        return False
    try:
        _worktree_creation._retained_checkout(context.spec, context.issue.number, rebasing=True)
    except _worktree_naming.BranchRefused:
        return False
    return True


def _restores_the_checkout(spec, issue_number: int, state) -> None:
    """Try to bring back the checkout an unanswered anchor is about, and nothing else.

    Restored through the creator a live pull request's checkout comes from
    (`_ensure_pr_worktree`), under its rules. A restore that fails is logged
    rather than raised: the dispatcher still holds the tick, and the next one
    tries again. A record naming no branch live work may use restores nothing,
    and neither does a branch or checkout the creator refuses: the refusal has
    been said where it was met, and the hold stands with nothing restored for a
    human to reconcile.
    """
    try:
        _worktree_creation._ensure_pr_worktree(
            spec, issue_number,
            branch=_worktree_naming._resolve_branch_name(
                state, spec, issue_number,
            ),
        )
    except _worktree_naming.BranchRefused:
        return
    except Exception:  # noqa: BLE001 - a checkout that will not restore stays held and is retried next tick
        log.exception(
            "issue=#%d could not restore the checkout its auto-rebase anchor "
            "names; the dispatcher still holds its handler and retries next "
            "tick",
            issue_number,
        )
