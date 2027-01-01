# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A requirements edit on an already open PR, and the hand-back a stale approval owes.

What each outcome of the resume does, and the order the writes keep around it and
the relabel, are in `docs/state-machine.md#_handle_in_review-label-in_review`
("`_handle_in_review`"); what its prompt quotes and its record may settle is in
`docs/state-machine.md#user-content-drift-detection`.
"""
from __future__ import annotations

import logging

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_settlement as _delivery_settlement,
    drift as _engine_drift,
    drift_delivery as _drift_delivery,
    guards as _guards,
    report_delivery as _report_delivery,
    report_records as _records,
    usage as _usage,
)
from orchestrator.workflow.engine.delivery_records import PromptDeliverySnapshot
from orchestrator.workflow.stages.implementing import (
    drift_road as _drift_road,
    resume as _dev_resume,
    resume_batch as _resume_batch,
    resume_request as _dev_resume_request,
    worktree as _dev_worktree,
)
from orchestrator.workflow.stages.in_review import (
    feedback as _feedback,
    models as _models,
    state as _state,
    surfaces as _surfaces,
    watermarks as _watermarks,
)
from orchestrator.workflow.stages.validating import (
    drift_outcomes as _drift_outcomes,
    models as _validating_models,
    report_settlement as _report_settlement,
    review_coverage as _review_coverage,
    state as _validating_state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The outcomes that answer the edit, each of which takes the issue back to review.
_BACK_TO_REVIEW = frozenset((
    _validating_state._OUTCOME_PUSHED,
    "ack",
    _validating_state._OUTCOME_REPORTED,
))


def _drift_unread_pr_conv(ctx: _models._InReviewContext) -> list:
    """Capture unread PR-conversation comments, less our own posts and bare run-grant commands."""
    orchestrator_ids = _comments._orchestrator_ids(ctx.state)
    return _feedback._drop_orchestrator_comments(
        _surfaces._unread_pr_conversation(ctx.gh, ctx.pr, ctx.state),
        orchestrator_ids,
    )


def _resume_dev_for_drift(
    ctx: _models._InReviewContext, unread_pr_conv: list,
) -> _models._DriftResume:
    """Resolve the worktree, notify the pull request, and resume the locked dev
    session with the updated body, a bounded excerpt of the issue thread, and what
    the prompt's delivery record admits of the pull request's unread conversation
    (`drift_delivery._pr_drift_resume_prompt`), the record the run is returned with.
    """
    # The checkout this resume runs in, recreated on the resolved branch
    # where the path is gone -- and taken ahead of the notice, so a record
    # naming no branch live work may use is refused before anything is said
    # or run.
    wt = _dev_worktree._ensure_resume_worktree(ctx.spec, ctx.issue, ctx.state)
    _comments._post_pr_comment(
        ctx.gh, int(ctx.pr_number), ctx.state,
        ":pencil2: issue body changed; resuming dev session.",
    )
    checkout = _drift_road.launched_in(ctx.spec, ctx.issue.number, ctx.state, wt)
    answered = _drift_delivery._pr_drift_resume_prompt(
        ctx.gh, ctx.issue, ctx.state, unread_pr_conv,
    )
    wt, dev_result, paused = _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        ctx.gh, ctx.spec, ctx.issue, ctx.state, answered.text,
        # The frozen conversation a rotated, retired or poisoned session's
        # respawn is re-grounded with, handed over rather than read again:
        # taken there it would be a second reading, newer than the record this
        # tick settles, carrying a comment the settlement would leave unread.
        delivery=answered.delivery,
        # The drift road, frozen over that same reading, so a report captured
        # from a held return can still be recovered.
        completion=_drift_road.road(
            WorkflowLabel.IN_REVIEW,
            ctx.state,
            _drift_road.DriftReading.over_both_surfaces(answered.delivery, ctx.state),
            checkout,
        ),
    ))
    ctx.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    return _models._DriftResume(
        worktree=wt, dev_result=dev_result, paused=paused, before_sha=checkout.before_sha,
        delivery=answered.delivery,
    )


def _dispose_drift_result(
    ctx: _models._InReviewContext,
    resume: _models._DriftResume,
) -> None:
    """Settle what the resume's prompt delivered, dispose of the run (a
    no-commit `ACK:` is no park), and on a pushed fix, an ack, or a report with
    no commit bounce DIRECTLY back to `validating` with `review_round` reset.

    A recovery whose first carry could not read is held instead, with nothing
    posted or written.
    """
    consumed = _settles_what_it_delivered(ctx, resume)
    # Carried TWICE: here ahead of the disposition's own writes, and below over
    # the notices it posts.
    carried = _watermarks._bump_in_review_watermarks(ctx, delivered=consumed)
    # A captured report handed on past an unread carry would leave the feedback
    # its prompt quoted to buy a `fixing` round.
    if not carried and resume.carried is not None:
        ctx.state.withheld = True
        return
    outcome = _drift_outcomes._post_user_content_change_result(
        ctx.gh, ctx.spec, ctx.issue, ctx.state,
        _validating_models._DevFixRun(
            resume.worktree, resume.dev_result, resume.before_sha,
            handed=_records.HandedRun(
                WorkflowLabel.IN_REVIEW, resume.requirements_revision,
            ),
        ),
    )
    _watermarks._bump_in_review_watermarks(ctx, delivered=consumed)
    if outcome in _BACK_TO_REVIEW:
        _relabels_for_review(ctx)
    else:
        # The marker of the move still owed was staged with the hash; this
        # write carries both where none of the disposition's already has.
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    # Bound only once the relabel and its write are behind it: a process
    # dying before this line leaves the report owed.
    if outcome in _validating_state._REPORTING_OUTCOMES:
        _report_settlement._settles_the_report(
            ctx.gh, ctx.spec, ctx.issue, ctx.state, WorkflowLabel.VALIDATING,
        )


def _settles_what_it_delivered(
    ctx: _models._InReviewContext, resume: _models._DriftResume,
) -> PromptDeliverySnapshot | None:
    """Stage the frozen prompt as read, and return the record the cursor carry is handed.

    Only the issue thread's half and the requirements revision are settled:
    `pr_last_comment_id` spans BOTH IssueComment surfaces, and is left to
    `watermarks._bump_in_review_watermarks`.

    None is a run that never read the prompt through, with nothing settled.

    A recovery's carry is handed `carried` instead. Settled from, that record
    would carry the reply boundary past what the excerpt bound left out.
    """
    if not _resume_batch._counts_as_delivered(resume.dev_result, resume.paused):
        return None
    _delivery_settlement.settle(_drift_delivery._settled_half(resume.delivery), ctx.state)
    return resume.delivery if resume.carried is None else resume.carried


def _relabels_for_review(ctx: _models._InReviewContext) -> None:
    """Move the label to `validating`, between the write asking for the fresh
    round and the owed-move marker and the write taking the marker off.
    """
    _state.stages_the_handoff(ctx.state, owed_publication=(
        _report_delivery.owes_a_report(ctx.state)
        or bool(ctx.state.get(_validating_state._OPEN_DRIFT))
    ))
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    ctx.state.set(_state._HANDOFF_PENDING, None)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _hands_a_stale_approval_back(ctx: _models._InReviewContext) -> bool:
    """Send an issue whose approval no longer covers its work back to review.

    True where it did, and the caller must return. True as well where the
    location of the approved report could not be read, which HOLDS the tick with
    nothing written.
    """
    stands = not _state.owes_validating_a_move(ctx.state) and (
        _review_coverage._approval_stands(ctx.gh, ctx.state)
    )
    if stands:
        return False
    if stands is None:
        log.info(
            "issue=#%s could not re-read the developer report its approval "
            "covered on PR #%s; holding the tick", ctx.issue.number, ctx.pr_number,
        )
        return True
    log.warning(
        "issue=#%s owes PR #%s a move to validating its approval no longer "
        "covers; handing it back rather than acting on a stale approval",
        ctx.issue.number, ctx.pr_number,
    )
    _relabels_for_review(ctx)
    return True


def _handle_user_content_drift(ctx: _models._InReviewContext) -> bool:
    """Resume the dev when the requirements moved off the recorded baseline.

    Returns True when drift was detected, whatever came of the resume (the
    caller must return), False when there is no drift.
    """
    new_hash = _engine_drift._detect_user_content_change(ctx.gh, ctx.issue, ctx.state)
    if new_hash is None:
        return False
    ctx.state.set(_pinned_keys.USER_CONTENT_HASH, new_hash)
    # Staged beside the hash, because the two may never become durable apart: a
    # hash that landed alone would leave the edit read and no move owed for it.
    ctx.state.set(_state._HANDOFF_PENDING, True)
    resume = _resume_dev_for_drift(ctx, _drift_unread_pr_conv(ctx))
    # Never invoked, taken for an interruption by the guard, or held (`paused` /
    # `backlog` added mid-run, or another hold the resume answers): the
    # disposition is withheld, so the hash and the marker staged above are not
    # written and the edit stays re-detectable. What a held return may
    # still write is `docs/contracts.md#c-10-pauses-and-parks`'s to say.
    if _guards._ignore_if_never_invoked(ctx.issue, resume.dev_result):
        return True
    if _guards._ignore_if_interrupted(ctx.issue, resume.dev_result):
        return True
    if resume.paused:
        return True
    _dispose_drift_result(ctx, resume)
    return True
