# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one finish of a landed automatic PR base rewrite, whichever road reached it.

`finalizes` runs under the issue writer claim its caller already holds and asks
for none of its own, since that very hold would refuse it. One of its writes
(`rewrite_finish_writes`) refused or never confirmed stops the route there,
with no later step of it taken. The attempt is retired last, behind the route,
so a finish cut short before then leaves it for a later tick's recovery to
finish.

What a finish takes in, the order it keeps, its checkpoints, and what it holds
or parks over are in `docs/state-machine.md#base-refresh` ("The base-rewrite
finalization contract").
"""
from __future__ import annotations

import logging

from orchestrator.git.base_sync import (
    attempt_records as _attempt_records,
    attempts as _attempts,
    state as _base_sync_state,
)
from orchestrator.git.base_sync.models import _AutoRebaseRecoveryContext
from orchestrator.git.base_sync.rewrite_handoffs import _LandedRewrite
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import replay_evidence as _replay_evidence
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    report_rewrite_debt as _rewrite_debt,
    rewrite_finish_captured as _captured,
    rewrite_finish_debt as _debt,
    rewrite_finish_notices as _notices,
    rewrite_finish_settlement as _settlement,
    rewrite_finish_writes as _writes,
)
from orchestrator.workflow.engine.rewrite_finish_events import method, prepares_the_record
from orchestrator.workflow.engine.rewrite_finish_models import FinishOutcome, FinishRoad, LandedFinish
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def finalizes(finish: LandedFinish) -> FinishOutcome:
    """Finish the route behind `finish`'s landing, at most once; what it came to.

    ROUTED and CONTINUED retired the attempt; any other outcome stopped the
    route, with no later step of it taken. Over a landing `_finishable`
    refuses, a transaction recorded for its head is proved again whole and
    abandoned where anything it rests on moved
    (`rewrite_finish_captured.stands_before_the_route`), so putting what moved
    back behind an abandonment that landed revives nothing.
    """
    if not _finishable(finish):
        return _captured.stands_before_the_route(finish, behind=FinishOutcome.UNFINISHABLE, whole=True)
    announced = _attempts._already_announced(finish.state, finish.head)
    stopped = _resolves(finish, announced=announced)
    if stopped is not None:
        return stopped
    headed = FinishOutcome.CONTINUED if finish.behind else FinishOutcome.ROUTED
    return _routes(finish, headed, announced=announced)


def finishes_the_recovery(context: _AutoRebaseRecoveryContext, landing: _LandedRewrite) -> bool:
    """Finish a landing a recovery made or found on the RECOVERY road; whether the recovery owns the tick.

    Only a finish that found the base advanced past the landed head again
    leaves the tick to the caller: it retired the attempt without routing, and
    another rebase is what moves that head along.
    """
    finished = finalizes(LandedFinish(
        gh=context.gh,
        spec=context.spec,
        issue=context.issue,
        state=context.state,
        landed=landing,
        label=_replay_evidence._recovered_stage(context.label),
        road=FinishRoad.RECOVERY,
        retry=context.unparking_consumed_max,
    ))
    return finished is not FinishOutcome.CONTINUED


def _finishable(finish: LandedFinish) -> bool:
    """Whether `finish`'s landing is one this finish may complete; the reason logged where not."""
    state = finish.state
    refusals = (
        (not finish.landed.landed, "the remote was not shown standing on it"),
        (not finish.moved, "the rewrite moved nothing"),
        (finish.refused, "a guard refused its publication"),
        (
            not finish.anchor or state.get(_base_sync_state._PENDING_PUSH_SHA) != finish.anchor,
            "no attempt anchored to the head it replaced is pinned",
        ),
        (
            _rewrite_debt.pinned_pull_request(state) != finish.pr_number,
            "the issue pins another pull request than the attempt was made for",
        ),
        (not _vouched(finish), "the attempt's record of its replay does not name it"),
        (_attempts._foreign_mark(state, finish.head), "a finish recorded announcing another head"),
        (finish.behind is None, "the base its head is counted against could not be read"),
    )
    refusal = next((reason for refused, reason in refusals if refused), None)
    if refusal is None:
        return True
    log.warning(
        "issue=#%d not finishing the base rewrite that published %.8s on PR #%d: %s",
        finish.issue.number, finish.head, finish.pr_number, refusal,
    )
    return False


def _vouched(finish: LandedFinish) -> bool:
    """Whether the attempt's own record of its replay leaves the landed head its own.

    The landing proves where the remote stands, not whose push put it there:
    the record is what the attempt wrote about the replay it made, so a record
    naming another head, made for another pull request or stage than the
    landing's attempt, damaged, or never written at all, says this is no
    landing of this attempt's. A record whose terms stand and that names no
    head yet is no contradiction (`attempt_records._pending_rewrite`), and
    vouching for the landing there (the transfer permission that licensed its
    push) is the recovery's, ahead of handing it over.
    """
    recorded = _attempt_records._pending_rewrite(finish.state)
    attempt = finish.landed.candidate.attempt
    if not recorded.is_declared:
        return False
    terms = (recorded.pr_number, recorded.stage) == (attempt.pr_number, attempt.stage)
    return terms and recorded.sha in {"", finish.head}


def _checkpoints(finish: LandedFinish, *, announced: bool) -> FinishOutcome | None:
    """Announce the landing where nothing has yet, and write the debt it stages; None to go on to the route.

    A debt with no room stops the finish at the park `rewrite_finish_writes.parks` attempts.
    Over a standing claim the rewrite cannot be carried onto, none is
    staged and the finish goes on (`rewrite_finish_debt.stages`). Behind a mark that already names
    this head a staged debt lands alone, and only where the comment does not carry it yet.
    An announcement's two writes -- the checkpoint, with room for the notice's ledger entry, and
    the event record's own (`rewrite_finish_events.prepares_the_record`) -- are prepared before
    its notice, so a comment without room for either posts and files nothing. The checkpoint,
    which carries the mark and whatever debt was staged, lands behind the notice and the event.
    """
    staged = _writes.staging(finish)
    measured = _debt.announcement(staged, finish.head, announced=announced)
    if not _debt.stages(finish, staged, measured):
        return _writes.parks(finish)
    if announced:
        carried = _commit_models.spelled(finish.state.state_data, _rewrite_debt.REWRITE_DEBT)
        if _commit_models.spelled(staged.state_data, _rewrite_debt.REWRITE_DEBT) == carried:
            return None
        return _writes.lands(finish, staged, _writes.CHECKPOINT)
    staged.set(_base_sync_state._PENDING_ANNOUNCED_EVENT, finish.head)
    staged.set(_pinned_keys.REVIEW_ROUND, 0)
    staged.set(_base_sync_state._PENDING_ANNOUNCED_SHA, finish.head)
    stopped = _writes.prepares(finish, staged, _writes.CHECKPOINT, ledger_entry=True)
    if stopped is None:
        stopped = prepares_the_record(finish)
    if stopped is None:
        stopped = _notices.announces(finish, staged)
    if stopped is not None:
        return stopped
    log.info(
        "issue=#%d announced the base rewrite PR #%d landed on %.8s (%s)",
        finish.issue.number, finish.pr_number, finish.head, method(finish),
    )
    return _writes.lands(finish, staged, _writes.CHECKPOINT)


def _resolves(finish: LandedFinish, *, announced: bool) -> FinishOutcome | None:
    """Resolve the landed head's evidence, then announce it and write its checkpoint; None to go on to the route.

    The evidence comes first, so a head to be routed is announced only once
    that is settled, retired, or left to the fresh reviewer. Over a debt the
    comment has no room for, nothing is run or recorded ahead of the park it
    stops at (`rewrite_finish_debt.fits`). The checkpoint measures the debt again,
    since what the evidence recorded can take that room. Whatever stops there
    stops the route behind the last word over a transaction still recorded
    for the head (`rewrite_finish_captured.stands_before_the_route`).
    """
    if _debt.fits(finish, announced=announced):
        stopped = _settlement.resolves(finish)
        if stopped is not None:
            return stopped
    stopped = _checkpoints(finish, announced=announced)
    if stopped is None:
        return None
    return _captured.stands_before_the_route(finish, behind=stopped)


def _routes(finish: LandedFinish, headed: FinishOutcome, *, announced: bool) -> FinishOutcome:
    """Retire the attempt and take the route `headed` names; `headed`, or where the write behind it stopped.

    The retirement is prepared before the relabel, so none is made where the
    comment already refuses that write, and lands behind it, so the anchor
    stands until the route is behind it. A routed head is relabelled to
    `workflow:validating` unless the mark the tick read already names it and
    the issue already wears that label, so a finish lost between the relabel
    and the retirement is not relabelled a second time.
    """
    stopped = _writes.prepares(finish, _writes.retirement(finish), _writes.FINISH)
    if stopped is not None:
        return stopped
    relabelled = announced and finish.label == WorkflowLabel.VALIDATING
    if headed is FinishOutcome.ROUTED and not relabelled:
        finish.gh.set_workflow_label(finish.issue, WorkflowLabel.VALIDATING)
    stopped = _writes.lands(finish, _writes.retirement(finish), _writes.FINISH)
    if stopped is not None:
        return stopped
    log.info(
        "issue=#%d finished the base rewrite PR #%d landed on %.8s: %s",
        finish.issue.number, finish.pr_number, finish.head, headed.value,
    )
    return headed
