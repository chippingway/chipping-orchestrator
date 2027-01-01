# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The park a handed change request's developer launch takes where it may have run, and what moves it on instead.

A launch the run ledger cannot rule out (`review_handoffs.HandedLaunch.owed`) is not made
again: its start is written before the spawn, so the developer may have run and had its
result discarded -- as under a live pause that captured no report -- or never been spawned,
and a second launch may pay for a second run over feedback one already answered.

What moves such a request on instead, and how the park is measured, noticed,
and committed, are in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import logging
from collections.abc import Callable

from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    report_commits as _commits,
    review_verdict_records as _verdict_records,
)
from orchestrator.workflow.stages.implementing import state as _implementing_state
from orchestrator.workflow.stages.validating import (
    review_claims as _claims,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
    review_handoffs as _handoffs,
    review_parks as _parks,
    review_verdicts as _verdicts,
    review_writes as _review_writes,
    stranded as _stranded,
)
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")

_PARK_EXECUTION_FAILED = _implementing_state._PARK_EXECUTION_FAILED

# The park's write: the verdict it drops and the anchor it puts back go down beside its flags.
PARK = _commits.ReportWrite(
    owned=_review_writes._PARKED | {_pinned_keys.REVIEW_RETURNED_VERDICT, _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID},
    decided_on=_review_writes.VERDICT_STANDS_ON | _review_writes._PARK_FLAGS | _handoffs.RUN_LEDGER | {
        _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID,
    },
)

_UNFINISHED = (
    "the developer this reviewer's change request was handed to may have been "
    "started and left no result, so nothing says whether it ever ran, and the "
    "reviewer's feedback was not handed on a second time. Reply "
    "`/orchestrator continue` to hand that feedback to a fresh developer session."
)


def has_moved_on(
    launch: _handoffs.HandedLaunch, *, claimed: bool = True,
) -> tuple[bool | None, _stranded._StrandedEvidence | None]:
    """Whether a handed request whose launch may have run has moved on, and the branch reading that said so.

    The evidence it claims no longer the settled evidence says so first, where
    `claimed`, with no reading of the branch at all; then a commit the checkout
    carries that the pull request has not got, loose work there, or a remote
    that moved past it. False only where the branch is proved to carry nothing
    unpublished, and None where that reading did not settle it (`stranded.
    _StrandedEvidence.unread`), which proves nothing either way.

    Beside that answer, the one `stranded._stranded_evidence` reading it
    took, or None where the claim answered alone. `claimed` False asks the
    branch alone.
    """
    context, claim = launch.context, launch.handed.evidence
    if claimed and claim is not None and _claims.claim_standing(
        context.state, claim,
    ) is not _claims.ClaimStanding.SETTLED:
        return True, None
    branch = _stranded._stranded_evidence(context.spec, context.wt, context.state, context.issue)
    return (None if branch.unread else not branch.settled), branch


def parks(
    launch: _handoffs.HandedLaunch,
    moved_on: Callable[[], tuple],
) -> None:
    """Park `launch`, which may have run and left nothing to show, under `agent_execution_failed`, in one commit.

    `moved_on` is the caller's reading of whether the request has moved on
    (`has_moved_on`, whose answer leads what it returns), taken again behind
    the notice.

    Only behind the feedback anchor `/orchestrator continue` replays: the
    pinned one naming the post the verdict records, or none -- something
    cleared it -- which the park's own write puts back. One naming another
    comment, or spelled as no whole id, would not replay this reviewer's
    feedback, and a verdict naming no post vouches for none, so each holds the
    launch with nothing posted or written. The park's event goes out only once
    its commit is down.
    """
    context = launch.context
    if not _vouches(launch.handed, context.state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID)):
        log.warning(
            "issue=#%d its handed change request names feedback comment %s and "
            "the pinned anchor names %r; holding its launch rather than parking "
            "it where no continue could replay that feedback",
            context.issue.number, launch.handed.anchor, context.state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID),
        )
        return
    measured = dict(context.state.state_data)
    if not _prepares(launch):
        return
    posted = _parks._posts_the_notice(context.gh, context.issue, context.state, _UNFINISHED)
    lands = _lands(launch, measured, posted, moved_on)
    if lands is None or not _lands_the_park(launch):
        log.error(
            "issue=#%d wrote nothing behind the notice of its launch's park: its "
            "pinned comment would not read, moved what the park was decided on, "
            "or has no room beside what moved there", context.issue.number,
        )
        return
    if lands:
        context.gh.emit_event(
            "park_awaiting_human",
            issue_number=context.issue.number,
            stage=stage_name(context.gh.workflow_label(context.issue)),
            reason=_PARK_EXECUTION_FAILED,
        )


def _lands_the_park(launch: _handoffs.HandedLaunch) -> bool:
    """Land what the park settled on the state in hand, in its guarded commit (`PARK`); whether it landed."""
    context = launch.context
    return _review_writes.lands(context.gh, context.issue, context.state, PARK)


def _holds(launch: _handoffs.HandedLaunch, moved: bool | None) -> bool:
    """Whether what the park read behind its notice holds it for a later tick, with the request kept handed.

    A branch nobody could read (`moved` None) proves nothing either way, and a
    run ledger -- laid over the state in hand by that reading -- that rules
    out every start of this launch (`HandedLaunch.owed`) is a launch owed
    again, which the next entry makes rather than parks.
    """
    return moved is None or launch.owed()


def _vouches(handed: _verdict_records.ReturnedVerdict, pinned: object) -> bool:
    """Whether the anchor `pinned` is the post `handed` records, or none: something cleared it."""
    if handed.anchor is None:
        return False
    return pinned is None or _pinned_values.as_recorded_number(pinned) == handed.anchor


def _prepares(launch: _handoffs.HandedLaunch) -> bool:
    """Whether the park's commit would land now, its notice reserved; measured over the fresh comment, never written.

    Staged on a copy of the state in hand: the verdict handed dropped, the
    anchor put back as the verdict records it, and the park's flags set. A comment that will not
    read, was replaced, moved a record the park is decided on, or has no room
    for it answers False.
    """
    context = launch.context
    commit = _commits.ReportCommit(context.gh, context.issue, context.state)
    staged = commit.staging()
    _verdicts.drops_the_verdict(staged, only=launch.handed)
    staged.state_data.update({
        _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID: launch.handed.anchor,
        _pinned_keys.AWAITING_HUMAN: True,
        _pinned_keys.PARK_REASON: _PARK_EXECUTION_FAILED,
    })
    prepared = commit.prepares(staged, PARK, notice=True)
    if prepared.status is _commit_models.CommitStatus.PREPARED:
        return True
    log.error(
        "issue=#%d could not prepare the park of its handed change request's "
        "launch over the pinned comment (%s); posting and writing nothing",
        context.issue.number, prepared.refusal.value,
    )
    return False


def _lands(
    launch: _handoffs.HandedLaunch,
    measured: dict,
    posted: int | None,
    moved_on: Callable[[], tuple],
) -> bool | None:
    """Stage the park's write behind its notice, which was `posted` as that id or None; whether it is to park.

    The subject is resolved again, what `moved_on` answers read again, and the comment read
    last, against `measured`, the comment as the tick held it. A move proved by any of the
    three drops the verdict, with no park. A park another road recorded, an anchor pointed
    at another comment, a reading nobody could take, a notice nothing identified, or a
    launch owed again (`_holds`) lands no park and keeps the verdict. The anchor is put
    back only by the park's commit: staged on the state in hand ahead of that reading, a
    restore would read as this tick's own move over a repoint another road made behind the
    notice, or put the anchor back beside a verdict and anchor another road dropped there.
    None where the comment will not read, which writes nothing.
    """
    context = launch.context
    stands = _review_coverage._subject_still_stands(context.gh, context.issue, context.state, launch.handed.subject)
    # The branch is read ahead of the comment, whose reading the park's
    # commit is captured over and has to be the last request before it.
    moved = moved_on()[0]
    reread = _review_comment._records_stand(context.gh, context.issue, context.state, measured, persisted=True)
    if reread is None:
        return None
    # The anchor as that reading spelled it, its absence included.
    context.state.state_data.pop(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, None)
    spelled = reread.read.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, _review_comment._ABSENT)
    if spelled is not _review_comment._ABSENT:
        context.state.set(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID, spelled)
    if _review_comment._moved(reread.read, measured, _review_writes.VERDICT_STANDS_ON):
        stands = False
    if stands is False or moved:
        log.info(
            "issue=#%d what its handed change request stands on moved behind "
            "the park notice; dropping the verdict for the stage's own road", context.issue.number,
        )
        _verdicts.drops_the_verdict(context.state, only=launch.handed)
        return False
    if (
        not (stands and posted is not None)
        or _holds(launch, moved)
        or context.state.get(_pinned_keys.AWAITING_HUMAN)
        or not _vouches(launch.handed, context.state.get(_pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID))
    ):
        log.warning(
            "issue=#%d landed no park of its handed change request's launch: its "
            "anchor moved, its subject or branch would not read, its notice left no "
            "id, another park stands, or its run ledger shows the launch owed again",
            context.issue.number,
        )
        return False
    _verdicts.drops_the_verdict(context.state, only=launch.handed)
    context.state.state_data.update({
        _pinned_keys.PENDING_FIX_REVIEWER_COMMENT_ID: launch.handed.anchor,
        _pinned_keys.AWAITING_HUMAN: True,
        _pinned_keys.PARK_REASON: _PARK_EXECUTION_FAILED,
    })
    return True
